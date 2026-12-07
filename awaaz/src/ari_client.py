"""Asterisk ARI WebSocket client for AWAAZ."""

import asyncio
import json
import os
import aiohttp
import websockets
from typing import Dict, Any, Optional, Callable, List
from urllib.parse import quote
import logging

logger = logging.getLogger(__name__)


class ARIClient:
    """Simplified ARI client for AWAAZ - connects to Asterisk via WebSocket."""

    def __init__(
        self,
        username: str,
        password: str,
        host: str,
        ari_port: int,
        stasis_app: str,
        ssl_verify: bool = True,
    ):
        self.username = username
        self.password = password
        self.host = host
        self.ari_port = ari_port
        self.stasis_app = stasis_app
        self.ssl_verify = ssl_verify

        self.http_base = f"http://{host}:{ari_port}/ari"
        safe_user = quote(username)
        safe_pass = quote(password)
        self.ws_url = (
            f"ws://{host}:{ari_port}/ari/events"
            f"?api_key={safe_user}:{safe_pass}&app={stasis_app}&subscribeAll=true"
        )

        self.websocket: Optional[websockets.WebSocketClientProtocol] = None
        self.http_session: Optional[aiohttp.ClientSession] = None
        self.running = False
        self.event_handlers: Dict[str, List[Callable]] = {}
        self._playback_waiters: Dict[str, asyncio.Future] = {}

    async def connect(self) -> bool:
        """Connect to Asterisk ARI WebSocket."""
        try:
            logger.info(f"Connecting to ARI at {self.host}:{self.ari_port}")
            
            # Test HTTP connection first
            if not self.http_session:
                self.http_session = aiohttp.ClientSession(
                    auth=aiohttp.BasicAuth(self.username, self.password),
                    trust_env=False,
                )

            async with self.http_session.get(f"{self.http_base}/asterisk/info") as resp:
                if resp.status == 401:
                    logger.error("[ARI] HTTP authentication failed (401 Unauthorized): verify ARI username/password against asterisk/ari.conf")
                    await self.disconnect()
                    return False
                if resp.status != 200:
                    logger.error(f"[ARI] HTTP endpoint failed: HTTP {resp.status}")
                    await self.disconnect()
                    return False
                logger.info("[ARI] HTTP authentication successful")

            # Connect WebSocket (bypass HTTP proxy for localhost ARI)
            self.websocket = await websockets.connect(
                self.ws_url,
                proxy=None,
                ping_interval=20,
                ping_timeout=20,
            )
            self.running = True
            logger.info("[ARI] WebSocket connected")
            return True

        except Exception as e:
            logger.error(f"Failed to connect to ARI: {e}")
            await self.disconnect()
            return False

    async def verify_auth(self) -> tuple[bool, str]:
        """Startup diagnostic testing ARI HTTP authentication without leaking connectors."""
        session = aiohttp.ClientSession(
            auth=aiohttp.BasicAuth(self.username, self.password),
            trust_env=False,
        )
        try:
            async with session.get(f"{self.http_base}/asterisk/info") as resp:
                if resp.status == 200:
                    return True, "HTTP 200 OK"
                if resp.status == 401:
                    return False, "HTTP 401 Unauthorized (check ASTERISK_ARI_USERNAME / ASTERISK_ARI_PASSWORD)"
                return False, f"HTTP {resp.status}"
        except Exception as exc:
            return False, f"{type(exc).__name__}: {exc}"
        finally:
            await session.close()

    async def disconnect(self):
        """Disconnect from ARI."""
        self.running = False
        if self.websocket:
            try:
                await asyncio.wait_for(self.websocket.close(), timeout=2.0)
            except Exception:
                pass
            self.websocket = None
        if self.http_session:
            try:
                await asyncio.wait_for(self.http_session.close(), timeout=2.0)
            except Exception:
                pass
            self.http_session = None
        logger.info("ARI disconnected")

    async def _safe_dispatch(self, handler: Callable[[str, Dict], Any], event_type: str, event: Dict[str, Any]):
        try:
            await handler(event_type, event)
        except Exception as exc:
            logger.error(f"ARI handler error for {event_type}: {exc}", exc_info=True)

    async def listen_events(self, handler: Callable[[str, Dict], Any]):
        """Listen for ARI events and dispatch to handler without blocking WebSocket reads."""
        if not self.websocket:
            logger.error("WebSocket not connected")
            return

        try:
            async for message in self.websocket:
                try:
                    event = json.loads(message)
                    event_type = event.get("type", "Unknown")
                    if event_type == "PlaybackFinished":
                        pb_id = (event.get("playback") or {}).get("id")
                        if pb_id:
                            self.notify_playback_finished(pb_id)
                    asyncio.create_task(self._safe_dispatch(handler, event_type, event))
                except json.JSONDecodeError:
                    logger.warning(f"Failed to parse ARI event: {message}")
        except Exception as e:
            logger.error(f"ARI listener error: {e}")
            self.running = False

    async def send_command(self, method: str, resource: str, data: Optional[Dict] = None) -> Dict[str, Any]:
        """Send HTTP command to ARI."""
        if not self.http_session:
            return {"status": 500, "error": "HTTP session not connected"}

        url = f"{self.http_base}/{resource}"
        try:
            async with self.http_session.request(method, url, json=data) as resp:
                if resp.status >= 400:
                    text = await resp.text()
                    logger.error(f"ARI error {resp.status}: {text}")
                    return {"status": resp.status, "error": text}
                if resp.status == 204:
                    return {"status": 204}
                return await resp.json()
        except Exception as e:
            logger.error(f"ARI HTTP request failed: {e}")
            return {"status": 500, "error": str(e)}

    async def answer_channel(self, channel_id: str) -> bool:
        """Answer a channel."""
        logger.info(f"Answering channel {channel_id}")
        resp = await self.send_command("POST", f"channels/{channel_id}/answer")
        return resp.get("status", 500) < 400

    async def hangup_channel(self, channel_id: str) -> bool:
        """Hang up a channel."""
        logger.info(f"Hanging up channel {channel_id}")
        resp = await self.send_command("DELETE", f"channels/{channel_id}")
        status = resp.get("status", 500)
        return status < 400 or status == 404  # 404 = already hung up

    async def get_caller_ani(self, channel_id: str) -> str:
        """Get caller phone number from channel variable."""
        try:
            resp = await self.send_command("GET", f"channels/{channel_id}/variable?variable=CALLERID(num)")
            ani = resp.get("value", "")
            return ani if isinstance(ani, str) else str(ani)
        except Exception as e:
            logger.warning(f"Failed to get ANI for {channel_id}: {e}")
            return ""

    async def play_sound(self, channel_id: str, sound_file: str) -> Optional[str]:
        """Play sound file on channel. Returns playback_id if successful."""
        if not sound_file.startswith("sound:"):
            sound_file = f"sound:{sound_file}"
        
        logger.info(f"Playing {sound_file} on {channel_id}")
        resp = await self.send_command("POST", f"channels/{channel_id}/play", data={"media": sound_file})
        
        if resp.get("id"):
            return resp["id"]
        return None

    async def set_channel_variable(self, channel_id: str, var_name: str, var_value: str) -> bool:
        """Set a channel variable."""
        resp = await self.send_command(
            "POST",
            f"channels/{channel_id}/variable",
            data={"variable": var_name, "value": var_value},
        )
        return resp.get("status", 500) < 400

    def notify_playback_finished(self, playback_id: str) -> None:
        """Resolve any waiter awaiting PlaybackFinished for playback_id."""
        fut = self._playback_waiters.pop(playback_id, None)
        if fut and not fut.done():
            fut.set_result(True)

    async def wait_for_playback(self, playback_id: str, timeout: float = 30.0) -> bool:
        """Wait for ARI PlaybackFinished event for the given playback_id."""
        if not playback_id:
            return False
        loop = asyncio.get_running_loop()
        fut = self._playback_waiters.get(playback_id)
        if fut is None:
            fut = loop.create_future()
            self._playback_waiters[playback_id] = fut
        try:
            await asyncio.wait_for(fut, timeout=timeout)
            return True
        except asyncio.TimeoutError:
            self._playback_waiters.pop(playback_id, None)
            logger.warning(f"Timed out waiting for PlaybackFinished on {playback_id}")
            return False

    async def create_bridge(self, bridge_type: str = "mixing") -> Optional[str]:
        """Create an Asterisk ARI bridge."""
        resp = await self.send_command("POST", "bridges", data={"type": bridge_type})
        return resp.get("id")

    async def add_channel_to_bridge(self, bridge_id: str, channel_id: str) -> bool:
        """Add a channel to an existing ARI bridge."""
        resp = await self.send_command(
            "POST",
            f"bridges/{bridge_id}/addChannel",
            data={"channel": channel_id},
        )
        return resp.get("status", 500) < 400

    async def destroy_bridge(self, bridge_id: str) -> bool:
        """Destroy an ARI bridge."""
        resp = await self.send_command("DELETE", f"bridges/{bridge_id}")
        status = resp.get("status", 500)
        return status < 400 or status == 404

    async def create_external_media(
        self,
        external_host: str,
        fmt: str = "slin16",
        encapsulation: str = "audiosocket",
        transport: str = "tcp",
        data: Optional[str] = None,
    ) -> Optional[str]:
        """Create an ExternalMedia AudioSocket channel in Stasis."""
        payload: Dict[str, Any] = {
            "app": self.stasis_app,
            "external_host": external_host,
            "format": fmt,
            "encapsulation": encapsulation,
            "transport": transport,
        }
        if data:
            payload["data"] = data
        resp = await self.send_command("POST", "channels/externalMedia", data=payload)
        return resp.get("id")

    async def is_app_registered(self) -> bool:
        """Check whether the configured Stasis application is currently registered in ARI."""
        resp = await self.send_command("GET", f"applications/{self.stasis_app}")
        return resp.get("status", 200) < 400 and bool(resp.get("name"))

    async def get_endpoint_state(self, extension: str, tech: str = "PJSIP") -> Optional[str]:
        """Return endpoint state ('online', 'offline', etc.) or None if not found."""
        resp = await self.send_command("GET", f"endpoints/{tech}/{extension}")
        if resp.get("status", 200) >= 400:
            return None
        return resp.get("state")

    async def originate_local_sip_call(
        self,
        extension: str,
        caller_id: str = "AWAAZ <3000>",
        variables: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Originate a local PJSIP call to a Zoiper extension (1001, 1002, or 1003) into Stasis."""
        if extension not in {"1001", "1002", "1003"}:
            return {"status": 400, "error": "Only local PJSIP extensions 1001, 1002, and 1003 are permitted"}
        payload: Dict[str, Any] = {
            "endpoint": f"PJSIP/{extension}",
            "app": self.stasis_app,
            "appArgs": "outbound",
            "callerId": caller_id,
            "timeout": 30,
        }
        if variables:
            payload["variables"] = variables
        logger.info(f"Originating local PJSIP call to PJSIP/{extension} in Stasis({self.stasis_app})")
        return await self.send_command("POST", "channels", data=payload)
