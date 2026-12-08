"""Entry point for the Electron-managed packaged local service."""
import os
import socket

import uvicorn

from backend.local_api import create_app


def main():
    token = os.environ.pop("DEVMATE_SESSION_TOKEN", "")
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        listener.bind(("127.0.0.1", 8000))
        uvicorn.Server(uvicorn.Config(create_app(token), access_log=False, proxy_headers=False)).run(
            sockets=[listener]
        )


if __name__ == "__main__":
    main()
