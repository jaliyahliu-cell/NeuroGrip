"""Bind feedback to the saved round and compare like-for-like results only."""
import json
from http.client import HTTPConnection
from pathlib import Path
import sys

root=Path(__file__).resolve().parent
agent=root/"Agent"
if not agent.is_dir():
    agent=Path.home()/"Desktop/RBCC/M2/Agent"
sys.path.append(str(agent))
from training_analysis import analyze, BALLOON, INVALID


def request_feedback(payload):
    conn=HTTPConnection("127.0.0.1",8018,timeout=8 if payload.get("external_consent") else 1)
    try:
        conn.request("POST","/training/feedback",json.dumps(payload,allow_nan=False),{"Content-Type":"application/json"})
        r=conn.getresponse()
        if r.status==200:
            result=json.loads(r.read(8192))
            if result.get("method") in ("local","deepseek","invalid") and result.get("text"):
                return result
    except Exception:
        pass
    finally:
        conn.close()
    return analyze(payload)


def attach(query,profile,sid,game,source,details,consent):
    hand=details["hand"]
    ft=details.get("ft") or {}
    payload=dict(game=game,source=source,hand=hand,completed=not details.get("manualStop"),
                 ft=ft,external_consent=bool(consent and source=="USB"))
    if source=="USB":
        rows=query("SELECT device_id,channel FROM game_runs WHERE session_id=? AND user_id=? AND game_id=? AND state='finished'",(sid,profile,game))
        if not rows or not all(rows[0]):
            return dict(text="本局设备记录尚未确认，暂不分析。",method="invalid")
        calibration=list(rows[0])
    else:
        calibration=["simulation"]
    if ft.get("error") or not ft:
        return dict(text=INVALID,method="invalid")
    config=[ft["target"],ft["tolerance"]] if game==BALLOON else [
        ft["on"],ft["off"],[[e["at"],e["duration"]] for e in ft["events"]]]
    signature=json.dumps([hand,calibration,config,"FT-1.v1"],separators=(",",":"))
    rows=query("""SELECT json_extract(details,'$.coach.value') FROM game_details
       WHERE profile=? AND game=? AND source=? AND id<>?
       AND json_extract(details,'$.coach.signature')=?
       AND json_extract(details,'$.coach.value') IS NOT NULL
       ORDER BY rowid DESC LIMIT 5""",(profile,game,source,sid,signature))
    payload["prior"]=[r[0] for r in rows]
    result=request_feedback(payload)
    if "value" in result:
        result["signature"]=signature
    return result
