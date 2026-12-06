"""Run inside the Open WebUI 0.13 backend as a cluster operator; secret on stdin."""

import asyncio
import os
from pathlib import Path
import sys

CHAT = "https://chat.shion1305.com"
SERVER = "https://stg.lfstaff.shion.dev/mcp"
CONNECTION = "lfstaff-stg"
CLIENT = "event-scheduler-openwebui"
CALLBACK = f"{CHAT}/oauth/clients/mcp:{CONNECTION}/callback"


async def configure():
    # kubectl exec doesn't inherit variables exported by the image entrypoint.
    if not os.environ.get("WEBUI_SECRET_KEY"):
        os.environ["WEBUI_SECRET_KEY"] = Path(os.environ["WEBUI_SECRET_KEY_FILE"]).read_text().strip()

    from starlette.requests import Request
    from sqlalchemy import select
    from open_webui.internal.db import get_async_db
    from open_webui.models.config import Config
    from open_webui.utils.oauth import encrypt_data, get_oauth_client_info_with_static_credentials, resolve_oauth_client_info

    secret = sys.stdin.read().strip()
    if not secret:
        raise SystemExit("Missing LFStaff client secret")
    request = Request({"type": "http", "method": "GET", "scheme": "https",
                       "server": ("chat.shion1305.com", 443), "path": "/", "headers": []})
    client = await get_oauth_client_info_with_static_credentials(
        request, f"mcp:{CONNECTION}", SERVER, oauth_client_id=CLIENT,
        oauth_client_secret=secret, oauth_scope="schedule:stage",
    )
    data = client.model_dump(mode="json")
    if data["redirect_uris"] != [CALLBACK] or data["resource"] != SERVER:
        raise SystemExit("Check the public WebUI URL and the staging resource metadata")

    key = "tool_server.connections"
    async with get_async_db() as db:
        row = (await db.execute(select(Config).where(Config.key == key).with_for_update())).scalar_one()
        connections = list(row.value)
        matches = [c for c in connections if (c.get("info") or {}).get("id") == CONNECTION]
        if matches:
            if len(matches) != 1 or matches[0].get("url") != SERVER or matches[0].get("auth_type") != "oauth_2.1_static":
                raise SystemExit("Connection ID is in use; review the existing entry")
            if resolve_oauth_client_info(matches[0]) != data:
                raise SystemExit("Registered credentials or metadata differ; rotate the saved client in Integrations")
            print("LFStaff staging client already registered")
            return
        connections.append({
            "type": "mcp", "url": SERVER, "path": "", "auth_type": "oauth_2.1_static",
            "key": "", "forward_cookies": False,
            "config": {"enable": True, "access_grants": []},
            "info": {"id": CONNECTION, "name": "LFStaff staging", "oauth_scope": "schedule:stage",
                     "oauth_client_info": encrypt_data(data)},
        })
        await Config.upsert({key: connections}, db=db)
        await db.commit()
    print("Registered LFStaff staging client")


if __name__ == "__main__":
    asyncio.run(configure())
