# Asterisk 23.5 PBX & PJSIP Setup

## Configuration Files (`asterisk/`)
- `pjsip.conf`: Transports (`transport-udp`, `transport-tcp`, `transport-ws`), Zoiper endpoints (`1001`, `1002`, `1003`), WebRTC endpoint (`2001`), and commented `[awaaz-trunk]` template.
- `extensions.conf`: Contexts `[awaaz-inbound]` (`3000`), `[awaaz-echo]` (`2000`), `[awaaz-browser]` (`2001`), `[awaaz-outbound]` (`_100[1-3]`), `[awaaz-trunk-outbound]` (`_+Z.`), `[internal]`, `[default]`.
- `rtp.conf`: `rtpstart = 10000`, `rtpend = 10020`, `icesupport = yes`, `stunaddr = stun.l.google.com:19302`.
- `http.conf` & `ari.conf`: HTTP/WS on `0.0.0.0:8088` (keep private in production) and ARI user `[awaaz_ari]`.

## NAT Traversal Flags (`pjsip.conf`)
Reference: [Configuring res_pjsip to work through NAT](https://docs.asterisk.org/Configuration/Channel-Drivers/SIP/Configuring-res_pjsip/Configuring-res_pjsip-to-work-through-NAT/)

- `rtp_symmetric=yes`: Send RTP back to the source IP/port of incoming RTP packets.
- `force_rport=yes`: Reply to the source UDP port for SIP signaling across NAT.
- `rewrite_contact=yes`: Rewrite Contact URI with observed public/LAN IP and port.
- `direct_media=no`: Keep Asterisk in the media path so ARI + AudioSocket always receive audio.

## Verification Commands
```bash
docker exec awaaz-asterisk asterisk -rx "pjsip show contacts"
docker exec awaaz-asterisk asterisk -rx "pjsip show endpoint 1002"
docker exec awaaz-asterisk asterisk -rx "core show channels verbose"
```
