"""Transform valid FT-1 samples into a de-identified request for one brief review."""
import json
import re
import math
from .session_review import valid, B, R, TARGETS
from collections import Counter


def number(v):
    return round(v,2) if type(v) in (int,float) and math.isfinite(v) else None


def evidence(rows):
    if Counter(x["game"] for x in rows)!=TARGETS or len({x["id"] for x in rows})!=6:
        return None
    groups={}
    rounds=[]
    for x in rows:
        if not valid(x) or x["source"] not in ("USB","Practice") or x["hand"] not in ("Left","Right"):
            continue
        c=x["coach"]
        f=c["features"]
        key=(x["game"],x["source"],x["hand"],str(c["signature"]))
        item=dict(game=x["game"],hand=x["hand"],mode=x["source"],
                  same_conditions=groups.setdefault(key,len(groups)+1),FT1=number(x.get("score")))
        if x["game"]==B:
            for field in ("inside","above","below","cv","rmse","change_pp"):
                item[field]=number(f.get(field))
        else:
            item.update(hits=f["hits"],completed_holds=f["holds"],late=number(f.get("late")))
            metrics=f.get("metrics") or []
            for k,v in zip(("grip_error_ms","grip_sd_ms","release_error_ms","miss_pct","incomplete_pct"),metrics):
                item[k]=number(v)
            holds=[e for e in x.get("events",[]) if isinstance(e,dict) and (number(e.get("duration")) or 0)>0]
            if len(holds)==3:
                item["hold_starts"]=sum(number(e.get("onset")) is not None for e in holds)
                item["hold_timing_ms"]=[dict(
                    start=number(e["onset"]-e["at"]) if number(e.get("onset")) is not None and number(e.get("at")) is not None else None,
                    release=number(e["release"]-e["at"]-e["duration"]) if number(e.get("release")) is not None and number(e.get("at")) is not None else None
                ) for e in holds]
        rounds.append(item)
    if not rounds:
        return None
    return dict(valid_rounds=rounds,excluded=6-len(rounds),
                simulation=all(x["mode"]=="Practice" for x in rounds),
                mixed=len({(x["hand"],x["mode"]) for x in rounds})>1)


from .patient_review import generate
