import logging

import uvicorn

from . import settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
uvicorn.run("app.main:app", host="0.0.0.0", port=settings.PORT, access_log=False, server_header=False,
            proxy_headers=False, ws_max_size=65536, ws_ping_interval=None)  # phones and pump() in main.py keep connections alive
# access.Gate reads the proxy's headers, so the list can change while running
