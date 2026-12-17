"""One read-only USB serial owner per FastAPI process."""
import asyncio
import json
from pathlib import Path
from typing import Literal
from fastapi import APIRouter,HTTPException
from pydantic import BaseModel,Field
import serial
from serial.tools import list_ports
import sensors

router=APIRouter(prefix="/api/usb",tags=["USB serial"])
settings=Path(__file__).with_name("usb.local.json")
lock=asyncio.Lock()
reader=None
active=None
last_error=None


class Port(BaseModel):
    port:str=Field(pattern=r"^COM[0-9]+$")
    baud:Literal[115200]=115200


def devices():
    return [p for p in list_ports.comports() if p.vid is not None and p.pid is not None]


def identity(p):
    return dict(vid=p.vid,pid=p.pid,serial_number=p.serial_number)


def saved():
    if settings.exists():
        try:
            v=json.loads(settings.read_text(encoding="utf-8"))
            Port.model_validate(v)
            if "vid" in v and "pid" in v and "serial_number" in v:
                return v
        except (ValueError,OSError,TypeError):
            pass
    return None


@router.get("/ports")
async def ports():
    found=await asyncio.to_thread(devices)
    return [{"port":p.device,"description":p.description,"vid":p.vid,"pid":p.pid} for p in found]


@router.get("/status")
async def status():
    return dict(open=active is not None,port=active.port if active else None,
                baud=active.baud if active else None,receiving=sensors.raw() is not None,ready=sensors.current() is not None,
                saved=saved() is not None,error=last_error)


async def consume(handle):
    global active,last_error
    partial=bytearray()
    skip=False
    try:
        while True:
            block=await asyncio.to_thread(handle.read, min(max(handle.in_waiting,1),4096))
            sensors.expire()
            for byte in block:
                if byte==10:
                    if partial and not skip:
                        try:
                            sensors.ingest(bytes(partial))
                        except ValueError as exc:
                            sensors.counts["rejected"]+=1
                            sensors.log(str(exc))
                    partial.clear()
                    skip=False
                elif not skip:
                    partial.append(byte)
                    if len(partial)>96:
                        skip=True
                        sensors.counts["rejected"]+=1
                        sensors.log("USB frame too long")
    except (OSError,serial.SerialException) as exc:
        last_error=str(exc)
        sensors.log("USB disconnected")
    finally:
        handle.close()
        active=None
        sensors.reset()


async def open_port(config,device):
    global reader,active,last_error
    if active:
        raise HTTPException(409,"Disconnect the active port first")
    try:
        h=await asyncio.to_thread(serial.Serial,device.device,config.baud,timeout=.05)
    except (OSError,serial.SerialException) as exc:
        last_error=str(exc)
        raise HTTPException(409,"USB port unavailable or in use") from exc
    active=Port(port=device.device,baud=config.baud)
    last_error=None
    sensors.reset()
    reader=asyncio.create_task(consume(h))
    sensors.log("USB serial opened · "+device.device)
    try:
        settings.write_text(json.dumps({**active.model_dump(),**identity(device)}),encoding="utf-8")
    except OSError:
        sensors.log("USB settings could not be saved")
    return await status()


@router.post("/connect")
async def connect(config:Port):
    async with lock:
        matches=[p for p in await asyncio.to_thread(devices) if p.device==config.port]
        if len(matches)!=1:
            raise HTTPException(404,"Select a detected USB serial port")
        return await open_port(config,matches[0])


@router.post("/reconnect")
async def reconnect():
    async with lock:
        prev=saved()
        if prev:
            matches=[p for p in await asyncio.to_thread(devices)
                     if all(prev[k]==v for k,v in identity(p).items())
                     and (p.serial_number or p.device==prev["port"])]
            if len(matches)==1:
                return await open_port(Port.model_validate(prev),matches[0])
        raise HTTPException(409,"No matching saved USB device")


@router.post("/disconnect")
async def disconnect():
    async with lock:
        if reader and not reader.done():
            reader.cancel()
            await asyncio.gather(reader,return_exceptions=True)
            sensors.log("USB serial closed")
        return await status()
