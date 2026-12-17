import json
from typing import Literal
from fastapi import HTTPException
from pydantic import BaseModel, Field

class Response(BaseModel):
    model: str=Field(min_length=1,max_length=100)
    text: str=Field(min_length=1,max_length=3000)

Module=Literal["ai","motion"]

def register(app,sql):
    sql("""CREATE TABLE IF NOT EXISTS sessions
         (id TEXT PRIMARY KEY, profile TEXT, finished TEXT, mode TEXT, samples TEXT)""")
    sql("""CREATE TABLE IF NOT EXISTS reports
         (id TEXT,module TEXT,model TEXT,body TEXT,received TEXT,PRIMARY KEY(id,module))""")

    @app.get("/api/users/{user_id}/sessions")
    def sessions(user_id:str):
        return sql("SELECT id,mode,finished,channel FROM sessions WHERE profile=? ORDER BY finished DESC",(user_id,))

    @app.get("/api/training/{sid}/results")
    def training(sid:str):
        rows=sql("SELECT * FROM sessions WHERE id=?",(sid,))
        if not rows:
            raise HTTPException(404,"Unknown practice session")
        row=rows[0]
        return dict(session_id=sid,user_id=row["profile"],mode=row["mode"],sample_hz=5,
                    channel=row["channel"],grip_pct=json.loads(row["samples"]),pressure_pct=json.loads(row["samples"]),finished=row["finished"])

    @app.get("/api/{module}/results/{sid}")
    def saved(module:Module,sid:str):
        data=sql("SELECT model,body AS text,received FROM reports WHERE id=? AND module=?",(sid,module))
        if not data:
            raise HTTPException(404,"No result received")
        return data[0]

    @app.post("/api/{module}/results/{sid}")
    def accept(module:Module,sid:str,data:Response):
        training(sid)
        sql("""INSERT INTO reports VALUES(?,?,?,?,datetime('now','localtime'))
              ON CONFLICT(id,module) DO UPDATE SET model=excluded.model,body=excluded.body,received=excluded.received""",
            (sid,module,data.model,data.text))
        return saved(module,sid)
