"""NG1 receiver. Only the serial reader feeds this module in the app."""
from collections import deque
from datetime import datetime
from time import monotonic
from statistics import median
from typing import Literal
from uuid import uuid4
import re
import csv
import io
from fastapi.responses import Response
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router=APIRouter(tags=["NG1 USB input"])
TIMEOUT=.5
frames=deque(maxlen=2400)
hall_samples=deque(maxlen=7)
events=deque(maxlen=80)
counts=dict(accepted=0,rejected=0,gaps=0,duplicates=0,restarts=0,timeouts=0,sockets=0)
started=monotonic()
channel="hall_raw"
rest=held=rest_noise=None
released=False
device_id=None
test_start=None
test_state="Idle"
record=[]
cycles=0
holding=False


def log(message):
    events.appendleft(dict(time=datetime.now().isoformat(timespec="seconds"),event=message))


def reset():
    global rest,held,rest_noise,released,device_id,test_start,test_state,holding,channel
    if test_start is not None:
        test_state="Interrupted"
    frames.clear()
    hall_samples.clear()
    rest=held=rest_noise=test_start=None
    released=holding=False
    channel="hall_raw"
    device_id="ng1-"+uuid4().hex


def expire():
    if frames and monotonic()-frames[-1][0]>=TIMEOUT:
        counts["timeouts"]+=1
        log("NG1 timeout · calibrate again")
        reset()


def raw():
    expire()
    return frames[-1][1] if frames else None


def current(at=None):
    expire()
    at=monotonic() if at is None else at
    for stamp,f in reversed(frames):
        if stamp<=at:
            if at-stamp<TIMEOUT and f["connected"] and f["device_id"]==device_id:
                return f
            break


def parse_ng1(line):
    if not re.fullmatch(rb"NG1,[0-9]{1,10},[0-9]{1,10}(?:,(?:-1|[0-9]{1,10})){3}\r?",line):
        raise ValueError("Invalid NG1 frame")
    t,seq,*adc=map(int,line.split(b",")[1:])
    if max(t,seq)>0xffffffff or max(adc)>4095:
        raise ValueError("NG1 value out of range")
    hall,fsr,emg=(None if v==-1 else v for v in adc)
    return dict(t_ms=t,seq=seq,hall_raw=hall,fsr_raw=fsr,emg_raw=emg)


def grip(value,rest,held):
    if None in (value,rest,held) or rest==held:
        return None
    return max(0.,min(100.,100*(value-rest)/(held-rest)))


def ingest(line):
    global released,device_id,test_start,test_state,holding,cycles
    f=parse_ng1(line)
    expire()
    now=monotonic()
    flag=""
    if frames:
        last=frames[-1][1]
        dt=f["t_ms"]-last["t_ms"]
        ds=f["seq"]-last["seq"]
        if dt==ds==0:
            counts["duplicates"]+=1
            return
        if dt<=0 or ds<=0:
            reset()
            counts["restarts"]+=1
            flag="restart"
            log("Device clock or sequence restarted · recalibrate")
        elif ds!=1 or dt>40:
            counts["gaps"]+=1
            flag="gap"
            log("Frame gap · incomplete grip discarded")
    if not device_id:
        reset()
    sample=f[channel]
    if channel=="hall_raw":
        if flag or sample is None:
            hall_samples.clear()
        else:
            hall_samples.append(sample)
            sample=median(hall_samples)
    value=grip(sample,rest,held)
    if held is not None and value is None:
        flag=flag or "missing"
    if flag:
        if released:
            device_id="ng1-"+uuid4().hex
        released=holding=False
    elif value is not None and value<=15:
        released=True
    f.update(grip=value,normalized_force=value/100 if released else None,connected=released,
             device_id=device_id,timestamp_ms=int(now*1000),source="live",channel=channel,
             rest=rest,held=held,flag=flag)
    frames.append((now,f))
    counts["accepted"]+=1
    if test_start is not None:
        elapsed=f["t_ms"]-test_start
        if elapsed>=30000:
            test_start=None
            test_state="Complete"
            log("30 s capture complete")
        else:
            if released and value>=30:
                holding=True
            elif holding and value is not None and value<=15:
                cycles+=1
                holding=False
            record.append(dict(elapsed_ms=elapsed,**f))


def calibration_stats(values, control):
    level=median(values)
    if control!="hall_raw":
        return level,max(values)-min(values)
    # Ignore isolated ADC spikes, but reject drift across the 300 ms window.
    ordered=sorted(values)
    iqr=ordered[11]-ordered[3]
    blocks=[median(values[i:i+5]) for i in (0,5,10)]
    return level,max(iqr,max(blocks)-min(blocks))


@router.post("/api/ng1/calibration/{step}")
async def calibrate(step:Literal["rest","held"],control:Literal["hall_raw","fsr_raw"]="hall_raw"):
    global rest,held,rest_noise,channel,released,device_id
    if not raw() or test_start is not None or counts["sockets"]:
        raise HTTPException(409,"Live input required. Finish recording or close the game first.")
    window=list(frames)[-15:]
    values=[f[control] for _,f in window]
    if len(values)<15 or None in values or any(f["flag"] or f["device_id"]!=device_id for _,f in window):
        raise HTTPException(409,"Wait for 15 continuous samples on the selected channel.")
    level,noise=calibration_stats(values,control)
    if step=="rest":
        channel=control
        rest,held,rest_noise=level,None,noise
    else:
        if rest is None or control!=channel:
            raise HTTPException(409,"Set rest on this channel first.")
        span=abs(level-rest)
        limit=max(15 if control=="hall_raw" else 0,3*max(rest_noise,noise))
        if span<=limit:
            message=(f"Rest {rest}, held sample {level}. Span {span} must exceed {limit}. "
                     f"Rest noise {rest_noise}, held noise {noise}. "
                     + ("Release and repeat Set rest." if rest_noise>noise and 3*rest_noise>=span
                        else "Hold a steady reference position and retry Set held."))
            log(message)
            raise HTTPException(409,message)
        held=level
    hall_samples.clear()
    if channel=="hall_raw":
        hall_samples.extend(values[-hall_samples.maxlen:])
    released=False
    device_id="ng1-"+uuid4().hex
    log("NG1 "+channel+" · "+step+" recorded")
    return dict(rest=rest,held=held,channel=channel)


@router.post("/api/ng1/test")
async def bench():
    global test_start,test_state,cycles,holding
    f=current()
    if not f or f["grip"]>15 or test_start is not None or counts["sockets"]:
        raise HTTPException(409,"Release the calibrated ball and close any game first.")
    record.clear()
    cycles,holding=0,False
    test_state="Recording"
    test_start=f["t_ms"]
    record.append(dict(elapsed_ms=0,**f))
    return {"duration_s":30}


@router.get("/api/ng1/record.csv")
async def capture():
    expire()
    if not record or test_start is not None:
        raise HTTPException(409,"No finished capture")
    buf=io.StringIO()
    writer=csv.DictWriter(buf,fieldnames=list(record[0]))
    writer.writeheader()
    writer.writerows(record)
    name="complete" if test_state=="Complete" else "partial"
    return Response(buf.getvalue(),media_type="text/csv",
                    headers={"Content-Disposition":f"attachment; filename=ng1-{name}.csv"})


@router.get("/api/device/status")
async def status():
    f=raw()
    return dict(source="live",receiving=bool(f),connected=bool(current()),recording=test_start is not None,
                channel=channel,device_id=f and f["device_id"],timeout_ms=500)


@router.get("/api/sensors/latest")
async def latest():
    return raw() or dict(source="live",connected=False,grip=None,normalized_force=None)


class Window(BaseModel):
    first: int=Field(ge=0,le=119)
    last: int=Field(ge=0,le=119)
    device_id: str


@router.post("/api/sensors/practice")
async def practice(w:Window):
    if w.first>w.last:
        raise HTTPException(422,"Sample range is reversed")
    now=monotonic()
    rows=[current(now-(w.last-i)/5) for i in range(w.first,w.last+1)]
    if not all(r and r["device_id"]==w.device_id for r in rows):
        raise HTTPException(409,"Missing input or changed device")
    return {"values":[round(r["grip"],2) for r in rows]}


@router.get("/api/developer/frames")
async def snapshot():
    expire()
    return [f for _,f in frames]


def diagnostics():
    f=raw()
    now=monotonic()
    recent=[(s,r) for s,r in frames if now-s<=5]
    hz=(len(recent)-1)/(recent[-1][0]-recent[0][0]) if len(recent)>1 and recent[-1][0]>recent[0][0] else None
    state="offline" if not f else "rest" if rest is None else "held" if held is None else "release" if not released else "ready"
    return dict(**counts,uptime_s=int(now-started),last_age_ms=int((now-frames[-1][0])*1000) if frames else None,
                rate_hz=round(hz,1) if hz else None,latest=f,events=list(events),
                calibration=state,rest=rest,held=held,channel=channel,cycles=cycles,
                hall_filter="median7",rest_noise=rest_noise,
                test_state=test_state,recording=test_start is not None,record_count=len(record),
                trace=[dict(seconds=round(s-now,3),fsr=r["fsr_raw"],hall=r["hall_raw"],emg=r["emg_raw"]) for s,r in recent])

