"""Keep the USB owner alive while either local UI is running."""
import asyncio
import socket
import time
import uvicorn


def ui_running():
    for port in (8534,8535):
        with socket.socket() as sock:
            sock.settimeout(.2)
            if sock.connect_ex(("127.0.0.1",port))==0:
                return True
    return False


async def main():
    server=uvicorn.Server(uvicorn.Config("game_server:app",host="127.0.0.1",port=8010,access_log=False))
    task=asyncio.create_task(server.serve())
    last=time.monotonic()
    while not task.done():
        await asyncio.sleep(3)
        if await asyncio.to_thread(ui_running):
            last=time.monotonic()
        elif time.monotonic()-last>30:
            server.should_exit=True
    await task


if __name__=="__main__":
    asyncio.run(main())
