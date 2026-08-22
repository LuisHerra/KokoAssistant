import asyncio
import sys
import time

if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

from koko.cli.client import KokoCLIClient
from koko.service.ipc_server import KokoIPCServer

async def run_headless_demo():
    print("=== KokoAssistant v2 — Headless Console & IPC Daemon Demo ===")
    
    server = KokoIPCServer(port=8766)
    server_task = asyncio.create_task(server.start())
    
    # Wait for server startup
    await asyncio.sleep(0.5)

    client = KokoCLIClient(port=8766)
    
    status = client.send_ipc_request("get_status")
    print(f"📡 IPC Status Check: {status}\n")

    queries = ["qué hora es", "pon el volumen al 30%"]
    for q in queries:
        print(f"koko> {q}")
        output = client.process_text(q)
        print(f"🤖 Response: {output}\n")

    if server.server:
        server.server.close()
        await server.server.wait_closed()
    server_task.cancel()

if __name__ == "__main__":
    try:
        asyncio.run(run_headless_demo())
    except (asyncio.CancelledError, KeyboardInterrupt):
        pass
