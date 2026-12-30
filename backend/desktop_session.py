"""Run the built desktop chat and a single ephemeral authenticated runtime together."""
import argparse
import asyncio
import os
from pathlib import Path
import platform
import secrets
import socket
import sys
import tempfile

import uvicorn
from dotenv import load_dotenv
from backend.local_api import create_app

ROOT = Path(__file__).resolve().parents[1]


async def launch(smoke: bool):
    load_dotenv(ROOT / ".env", override=False, encoding="utf-8-sig")
    os.environ.setdefault("DEVMATE_LOCAL_OLLAMA", "1")
    electron = ROOT / "desktop/node_modules/electron/dist/electron.exe"
    if not all(p.is_file() for p in (electron, ROOT / "desktop/dist/index.html", ROOT / "desktop/dist-electron/main.js")):
        raise SystemExit("Install desktop dependencies and run npm run build first.")
    token = secrets.token_urlsafe(32)
    env = {**os.environ, "DEVMATE_SESSION_TOKEN": token, "VITE_DEV_SERVER_URL": "http://127.0.0.1:8000/ui/"}
    env.pop("ELECTRON_RUN_AS_NODE", None)
    env.pop("DEVMATE_SMOKE", None)
    for name in tuple(env):
        if name.startswith("DEVMATE_LLM_"):
            env.pop(name)
    with tempfile.TemporaryDirectory() as session_dir, socket.socket() as listener:
        receipt = Path(session_dir) / "rendered.txt"
        if smoke:
            env["DEVMATE_SMOKE"] = str(receipt)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        listener.bind(("127.0.0.1", 8000))
        server = uvicorn.Server(uvicorn.Config(create_app(token), access_log=False, proxy_headers=False))
        serving = asyncio.create_task(server.serve(sockets=[listener]))
        process = None
        try:
            while not server.started:
                if serving.done():
                    await serving
                    raise RuntimeError("Local service failed to start")
                await asyncio.sleep(.02)
            process = await asyncio.create_subprocess_exec(str(electron), str(ROOT / "scripts/runtime-desktop.cjs"),
                                                         cwd=ROOT, env=env)
            closed = asyncio.create_task(process.wait())
            await asyncio.wait([closed, serving], return_when=asyncio.FIRST_COMPLETED,
                               timeout=40 if smoke else None)
            if not closed.done():
                process.terminate()
            code = await closed
            if smoke and code == 0:
                expected = f"Verified Python {platform.python_version()} (completed and verified)"
                rendered = receipt.read_text(encoding="utf-8") if receipt.exists() else ""
                if rendered != expected:
                    raise RuntimeError("Electron did not confirm the expected rendered result")
                print(f"Desktop chat displayed: {rendered}")
            return code
        finally:
            if process and process.returncode is None:
                process.terminate()
                await process.wait()
            server.should_exit = True
            await serving


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true", help="Submit the P1 request and verify the rendered result")
    sys.exit(asyncio.run(launch(parser.parse_args().smoke)))
