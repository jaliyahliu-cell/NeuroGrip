import asyncio
import sensors as hub
import reviews
import usb_device
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).parent
DB = ROOT / "live.sqlite3"
app = FastAPI(title="NeuroGrip integration API", version="1.0")
app.include_router(hub.router)
app.include_router(usb_device.router)
Game = Literal["balloon_flight", "rhythm_training"]
from typing import Annotated
User = Annotated[str,Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")]


def sql(statement, args=()):
    with closing(sqlite3.connect(DB)) as db, db:
        db.row_factory = sqlite3.Row
        return [dict(r) for r in db.execute(statement, args)]


sql("""CREATE TABLE IF NOT EXISTS game_runs (
    session_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, game_id TEXT NOT NULL,
    state TEXT NOT NULL, score INTEGER, duration_s REAL, accuracy_pct REAL, finished TEXT
)""")


class Launch(BaseModel):
    user_id: User
    game_id: Game


class Result(Launch):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    session_id: str
    score: int = Field(ge=0, le=1000000000)
    duration_s: float = Field(gt=0, le=86400)
    accuracy_pct: float = Field(ge=0, le=100)


reviews.register(app,sql)
for table in ("game_runs","sessions"):
    if "channel" not in {r["name"] for r in sql(f"PRAGMA table_info({table})")}:
        sql(f"ALTER TABLE {table} ADD COLUMN channel TEXT")
if "device_id" not in {r["name"] for r in sql("PRAGMA table_info(game_runs)")}:
    sql("ALTER TABLE game_runs ADD COLUMN device_id TEXT")


def require_input(sid):
    row=get_run(sid)
    frame=hub.current()
    if not frame or row["device_id"]!=frame["device_id"]:
        raise HTTPException(409,"NG1 signal interrupted. Start a new session.")



def get_run(sid):
    rows = sql("SELECT * FROM game_runs WHERE session_id=?", (sid,))
    if not rows:
        raise HTTPException(404, "Unknown session")
    return rows[0]


@app.get("/health")
def health():
    return {"service": "neurogrip-ng1"}


@app.post("/api/games/sessions")
async def launch(data: Launch):
    f=hub.current()
    if not f or hub.test_start is not None:
        raise HTTPException(409,"Waiting for USB input")
    sid = uuid4().hex
    sql("INSERT INTO game_runs(session_id,user_id,game_id,state,channel,device_id) VALUES (?,?,?,'ready',?,?)",
        (sid, data.user_id, data.game_id,f['channel'],f['device_id']))
    return {"session_id": sid, "path": f"/games/{data.game_id}/?session_id={sid}"}


@app.get("/api/games/config/{sid}")
def config(sid: str):
    return {**get_run(sid), "source":"live", "sample_hz": 50}


@app.post("/api/games/sessions/{sid}/{action}")
async def change(sid: str, action: Literal["start", "pause", "resume", "exit"]):
    if action!="exit":
        require_input(sid)
    before, after = {"start": ("ready", "playing"), "pause": ("playing", "paused"),
                     "resume": ("paused", "playing"), "exit": ("*", "exited")}[action]
    sql("""UPDATE game_runs SET state=? WHERE session_id=? AND state NOT IN ('finished','exited')
           AND (state=? OR ?='*')""", (after, sid, before, before))
    row = get_run(sid)
    if row["state"] != after and action != "exit":
        raise HTTPException(409, "Invalid transition")
    return row


@app.post("/api/games/results")
async def result(data: Result):
    if get_run(data.session_id)["state"]!="finished":
        require_input(data.session_id)
    sql("""UPDATE game_runs SET state='finished',score=?,duration_s=?,accuracy_pct=?,
           finished=datetime('now','localtime') WHERE session_id=? AND user_id=?
           AND game_id=? AND state='playing'""",
        (data.score, data.duration_s, data.accuracy_pct, data.session_id, data.user_id, data.game_id))
    row = get_run(data.session_id)
    if row["state"] != "finished" or any(row[k] != v for k,v in data.model_dump().items()):
        raise HTTPException(409, "Session or result mismatch")
    return row


@app.get("/api/users/{user_id}/games")
def history(user_id: User):
    return sql("""SELECT * FROM game_runs WHERE user_id=? AND state='finished'
                  ORDER BY finished DESC, rowid DESC""", (user_id,))


@app.websocket("/ws/sensors")
async def sensors(ws: WebSocket, session_id: str):
    if ws.headers.get("origin") not in (None, "http://" + ws.headers.get("host", "")):
        return await ws.close(code=1008)
    rows = sql("SELECT state,device_id FROM game_runs WHERE session_id=?", (session_id,))
    if not rows or rows[0]["state"] not in ("ready", "playing", "paused"):
        return await ws.close(code=1008)
    frame=hub.current()
    if not frame or frame["device_id"]!=rows[0]["device_id"]:
        return await ws.close(code=1013)
    device=frame["device_id"]
    await ws.accept()
    hub.counts["sockets"]+=1
    hub.log("Game stream opened")
    last_seq=frame["seq"]-1
    held=False
    try:
        while True:
            state = get_run(session_id)["state"]
            if state in ("finished", "exited"):
                return await ws.close()
            frame=hub.current()
            if not frame or frame["device_id"]!=device:
                sql("UPDATE game_runs SET state='exited' WHERE session_id=? AND state!='finished'",(session_id,))
                return await ws.close(code=1013)
            pending=[]
            for _,sample in reversed(hub.frames):
                if sample["seq"]<=last_seq or sample["device_id"]!=device:
                    break
                pending.append(sample)
            for sample in reversed(pending):
                last_seq=sample["seq"]
                prev=held
                if state=="playing":
                    held=sample["grip"]>15 if held else sample["grip"]>=30
                await ws.send_json(dict(sample,sensor_seq=last_seq,grip_event=held and not prev,
                                        release_event=prev and not held,state=state))
            await asyncio.sleep(.02)
    except (WebSocketDisconnect,OSError):
        pass
    finally:
        hub.counts["sockets"]-=1
        hub.log("Game stream closed")


@app.middleware("http")
async def record(request, call_next):
    response=await call_next(request)
    if request.method=="POST" and not request.url.path.startswith("/api/sensors/"):
        hub.log(f"{request.method} {request.url.path} · {response.status_code}")
    return response


@app.get("/api/developer/status")
async def diagnostics():
    d=hub.diagnostics()
    try:
        d["ft_count"]=0
        if sql("SELECT 1 FROM sqlite_master WHERE name='game_details'"):
            d["ft_count"]=sql("""SELECT COUNT(*) AS n FROM game_details d
                WHERE json_extract(details,'$.ft.version')='FT-1' AND (source='Practice' OR EXISTS
                (SELECT 1 FROM game_runs r WHERE r.session_id=d.id AND r.state='finished'))""")[0]["n"]
        d["database"]=sql("""SELECT (SELECT COUNT(*) FROM sessions) AS practice,
            (SELECT COUNT(*) FROM game_runs WHERE state='finished') AS games,
            (SELECT COUNT(*) FROM reports WHERE module='motion') AS motion,
            (SELECT COUNT(*) FROM reports WHERE module='ai') AS ai""")[0]
    except sqlite3.Error:
        d["database"]=None
    return d


from fastapi.responses import FileResponse


@app.get("/games/{game}/app.bundle.js")
def combined_game(game: Game):
    # Serve the integration build while retaining both original FT-1 folders.
    return FileResponse(ROOT / "replay-ft1.js", media_type="text/javascript", headers={"Cache-Control":"no-store"})


hub.log("Input service started")
app.mount("/games", StaticFiles(directory=ROOT / "games", html=True), name="games")
