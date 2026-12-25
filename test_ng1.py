"""Run python -B test_ng1.py [path to NeuroGrip-NG1.zip] with httpx installed."""
import asyncio
import csv
import io
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from fastapi.testclient import TestClient


def check_examples(path):
    with ZipFile(path) as z:
        for filename in ("NG1-SIM.txt","NeuroGrip-SIM-5.csv"):
            count=cycles=0
            active=False
            for line in z.read("NeuroGrip-NG1/"+filename).splitlines():
                if not line or line.startswith(b"t_ms"):
                    continue
                if filename.endswith(".txt"):
                    f=h.parse_ng1(line)
                    assert f["seq"]==count and f["t_ms"]==20*count
                    assert f["emg_raw"] is f["fsr_raw"] is None
                    v=h.grip(f["hall_raw"],1050,650)
                else:
                    t,a,b,source=line.split(b",")
                    assert source==b"sim"
                    v=(int(a)+int(b))/2
                count+=1
                if v>=30:
                    active=True
                elif active and v<=15:
                    active=False
                    cycles+=1
            assert (count,cycles)==(1000,5)
            print(filename,count,cycles)


def check():
    class Reader:
        def __init__(self):
            self.data=iter([b"boot\nNG",b"1,0,0,0,-1,-1\r\nNG1,20,1,1050,-1,-1\n",b"x"*99+b"\n"])
            self.in_waiting=100
        def read(self,size):
            data=next(self.data,None)
            if data is None:
                raise OSError("fixture end")
            return data
        def close(self):
            pass
    h.reset()
    asyncio.run(server.usb_device.consume(Reader()))
    assert h.counts["accepted"]==2 and h.counts["rejected"]==2 and h.raw() is None
    for line in (b"100,22,1",b"NG2,1,2,3,4,5",b"NG1,1,2,3,4,4096",b"NG1,4294967296,1,1,1,1",b"NG1,1,2,-2,1,1"):
        try:
            h.parse_ng1(line)
        except ValueError:
            continue
        raise AssertionError(line)
    assert h.parse_ng1(b"NG1,0,0,0,-1,4095\r")["hall_raw"]==0
    assert h.grip(None,2,3) is None and h.grip(1,0,0) is None
    i=0
    def feed(hall,fsr=-1,n=1):
        nonlocal i
        for _ in range(n):
            h.ingest(f"NG1,{20*i},{i},{hall},{fsr},-1".encode())
            i+=1
    def calibrate(step,channel="hall_raw",code=200):
        r=c.post("/api/ng1/calibration/"+step+"?control="+channel)
        assert r.status_code==code,r.text
    feed(1050,n=15)
    assert not h.current() and h.raw()["grip"] is None
    calibrate("rest","fsr_raw",409)
    for v in [1040]*7+[947]+[1040]*7:
        feed(v)
    calibrate("rest")
    feed(1045,n=15)
    calibrate("held",code=409)
    for v in range(1050,1125,5):
        feed(v)
    calibrate("held",code=409)
    assert h.held is None
    for v in [1085]*7+[1147]+[1085]*7:
        feed(v)
    calibrate("held")
    assert (h.rest,h.held)==(1040,1085)
    feed(1040,n=7)
    feed(1147)
    assert h.current()["grip"]==0 and h.raw()["hall_raw"]==1147
    feed(1050,n=15)
    calibrate("rest")
    feed(1050,n=15)
    calibrate("held",code=409)
    feed(650,n=15)
    calibrate("held")
    feed(1050,n=7)
    assert h.current()["grip"]==0
    assert c.post("/api/ng1/test").status_code==200
    for _ in range(5):
        feed(650,n=50)
        feed(1050,n=50)
    feed(1050,n=1000)
    rows=list(csv.DictReader(io.StringIO(c.get("/api/ng1/record.csv").text)))
    assert len(rows)==1500 and h.cycles==5 and rows[1]["fsr_raw"]==""
    assert c.get("/api/developer/status").json()["test_state"]=="Complete"
    for gid in ["balloon_flight","rhythm_training"]:
        feed(1050)
        user=dict(game_id=gid,user_id="isolated")
        sid=c.post("/api/games/sessions",json=user).json()["session_id"]
        assert c.post("/api/games/sessions/"+sid+"/start").status_code==200
        with c.websocket_connect("/ws/sensors?session_id="+sid) as ws:
            assert ws.receive_json()["grip"]==0
            feed(930,n=4)
            assert [ws.receive_json()["grip_event"] for _ in range(4)]==[False,False,False,True]
            feed(990,n=4)
            assert [ws.receive_json()["release_event"] for _ in range(4)]==[False,False,False,True]
            feed(1050,n=7)
            result=dict(**user,session_id=sid,score=71,accuracy_pct=65,duration_s=12)
            assert c.post("/api/games/results",json=result).status_code==200
    assert all(r["channel"]=="hall_raw" for r in c.get("/api/users/isolated/games").json())
    sid=c.post("/api/games/sessions",json=user).json()["session_id"]
    c.post("/api/games/sessions/"+sid+"/start")
    feed(650)
    i+=1
    feed(650)
    assert not h.current() and h.raw()["flag"]=="gap"
    feed(1050)
    assert h.current() and c.post("/api/games/results",json=dict(result,session_id=sid)).status_code==409
    i-=1
    feed(1050)
    assert h.counts["duplicates"]==1
    feed(-1)
    assert not h.current() and h.raw()["grip"] is None
    i=0
    feed(0,0)
    assert h.rest is None and h.raw()["flag"]=="restart"
    feed(0,0,15)
    calibrate("rest","fsr_raw")
    feed(0,400,15)
    calibrate("held","fsr_raw")
    feed(-1,0)
    feed(-1,200)
    assert h.current()["grip"]==50 and h.current()["channel"]=="fsr_raw"
    now=h.monotonic()
    h.monotonic=lambda: now+.501
    assert not h.current() and h.held is None
    print("PASS: parser, calibration, bench, games, history, gaps, missing, duplicates, restart, timeout")


if __name__=="__main__":
    root=Path(__file__).resolve().parent
    with TemporaryDirectory() as tmp:
        for name in ("sensors","usb_device","game_server","reviews"):
            shutil.copy(root/(name+".py"),tmp)
        (Path(tmp)/"games").mkdir()
        sys.path[:0]=[tmp,str(root/".deps")]
        import game_server as server
        import sensors as h
        assert server.DB.parent==Path(tmp)
        if len(sys.argv)>1:
            check_examples(sys.argv[1])
        with TestClient(server.app) as c:
            check()

