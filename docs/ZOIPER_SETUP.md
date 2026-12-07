# Zoiper Registration Guide (MacBook & Android)

## MacBook Zoiper (Extension `1001`)
- **Account / Username:** `1001`
- **Password:** See `asterisk/pjsip.conf` (`[auth1001]`)
- **Domain / Hostname:** `127.0.0.1:5060` (or `192.168.68.103:5060`)
- **Transport:** `UDP` (or `TCP`)
- **Codecs:** `PCMU (ulaw)`, `PCMA (alaw)`

## Android Zoiper (Extension `1002`)
1. Connect Android phone to the same Wi-Fi LAN as the MacBook.
2. Create a SIP account in Zoiper:
   - **Username:** `1002`
   - **Password:** See `asterisk/pjsip.conf` (`[auth1002]`)
   - **Hostname / Proxy:** `192.168.68.103:5060`
   - **Transport:** `SIP UDP`
3. Verify registration:
```bash
docker exec awaaz-asterisk asterisk -rx "pjsip show contacts"
```
4. Test extension-to-extension calling by dialing `1001` from Android (`1002`), or dial `3000` to reach AWAAZ.
