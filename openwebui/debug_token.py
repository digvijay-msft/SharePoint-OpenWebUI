"""Temporary debug script to inspect OAuth tokens in OpenWebUI DB."""
import sqlite3, json, base64

conn = sqlite3.connect("/app/backend/data/webui.db")
c = conn.cursor()
c.execute("SELECT user_id, token FROM oauth_session")
rows = c.fetchall()

for uid, token_data in rows:
    print("=== user=%s ===" % uid[:12])
    try:
        parsed = json.loads(token_data)
        print("  token is JSON, keys: %s" % list(parsed.keys())[:10])
        if "access_token" in parsed:
            at = parsed["access_token"]
            parts = at.split(".")
            if len(parts) >= 2:
                payload = parts[1] + "=" * (4 - len(parts[1]) % 4)
                decoded = json.loads(base64.urlsafe_b64decode(payload))
                print("  AT aud: %s" % decoded.get("aud"))
                print("  AT scp: %s" % decoded.get("scp"))
                print("  AT azp: %s" % decoded.get("azp"))
                print("  AT exp: %s" % decoded.get("exp"))
                print("  AT appid: %s" % decoded.get("appid"))
        if "id_token" in parsed:
            it = parsed["id_token"]
            parts = it.split(".")
            if len(parts) >= 2:
                payload = parts[1] + "=" * (4 - len(parts[1]) % 4)
                decoded = json.loads(base64.urlsafe_b64decode(payload))
                print("  ID aud: %s" % decoded.get("aud"))
    except json.JSONDecodeError:
        parts = token_data.split(".")
        print("  raw JWT, parts=%d" % len(parts))
        if len(parts) >= 2:
            payload = parts[1] + "=" * (4 - len(parts[1]) % 4)
            decoded = json.loads(base64.urlsafe_b64decode(payload))
            print("  aud: %s" % decoded.get("aud"))
            print("  scp: %s" % decoded.get("scp"))
