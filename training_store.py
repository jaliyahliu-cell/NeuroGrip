"""Local training ledger. Advice has no write path to active assignments."""
from contextlib import closing
from datetime import date
import json
import math
import os
import sqlite3
from uuid import uuid4
from patients import local_key, seal, unlock

GAMES=("balloon_flight","rhythm_training")
SCHEMA="""
CREATE TABLE IF NOT EXISTS training_tasks(
 profile TEXT NOT NULL, task_id TEXT NOT NULL, targets TEXT NOT NULL, game_order TEXT NOT NULL,
 hand TEXT, completed TEXT NOT NULL DEFAULT '{}', played_order TEXT NOT NULL DEFAULT '[]',
 status TEXT NOT NULL DEFAULT 'issued', created_at TEXT DEFAULT CURRENT_TIMESTAMP,
 PRIMARY KEY(profile,task_id));
CREATE TABLE IF NOT EXISTS patient_baselines(
 id INTEGER PRIMARY KEY, profile TEXT NOT NULL, hand TEXT NOT NULL, calibration TEXT NOT NULL,
 day TEXT NOT NULL, sample_count INTEGER NOT NULL, reference_values TEXT NOT NULL,
 personal_mean TEXT, metrics TEXT NOT NULL, pair_ids TEXT NOT NULL, algorithm TEXT NOT NULL,
 created_at TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(profile,hand,calibration,day));
CREATE TABLE IF NOT EXISTS anomaly_records(
 baseline_id INTEGER PRIMARY KEY REFERENCES patient_baselines(id), anomaly_type TEXT NOT NULL,
 indicators TEXT NOT NULL, deviation TEXT NOT NULL, algorithm TEXT NOT NULL,
 warning_status TEXT NOT NULL, detected_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS training_feedback(
 profile TEXT NOT NULL, task_id TEXT NOT NULL, review_id TEXT NOT NULL, method TEXT NOT NULL,
 performance TEXT NOT NULL, analysis BLOB NOT NULL, trend TEXT NOT NULL, daily_advice BLOB NOT NULL,
 salt BLOB NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
 PRIMARY KEY(profile,task_id,review_id), FOREIGN KEY(profile,task_id) REFERENCES training_tasks(profile,task_id));
CREATE TABLE IF NOT EXISTS patient_self_reports(
 id TEXT PRIMARY KEY, profile TEXT NOT NULL, task_id TEXT, salt BLOB NOT NULL, data BLOB NOT NULL,
 recorded_at TEXT DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY(profile,task_id) REFERENCES training_tasks(profile,task_id));
CREATE TABLE IF NOT EXISTS game_advice(
 profile TEXT NOT NULL, task_id TEXT NOT NULL, review_id TEXT NOT NULL, games TEXT NOT NULL,
 rounds TEXT, game_order TEXT, reason TEXT NOT NULL, method TEXT NOT NULL,
 created_at TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(profile,task_id,review_id),
 FOREIGN KEY(profile,task_id,review_id) REFERENCES training_feedback(profile,task_id,review_id));
"""

def init(path):
    with closing(sqlite3.connect(path)) as db:
        db.executescript("BEGIN IMMEDIATE;\n"+SCHEMA+"COMMIT;")

def issue(db,pid,task):
    target=task.get("demo_targets")
    if (not task.get("task_id") or task.get("paused") or not isinstance(target,dict)
        or set(target)!=set(GAMES) or any(type(n)!=int or n<1 for n in target.values())):
        return
    db.execute("""INSERT OR IGNORE INTO training_tasks(profile,task_id,targets,game_order)
                  VALUES (?,?,?,?)""",(pid,task["task_id"],json.dumps(target),json.dumps(task.get("game_order") or list(GAMES))))

def progress(db,pid,tid):
    row=db.execute("SELECT targets FROM training_tasks WHERE profile=? AND task_id=?",(pid,tid)).fetchone()
    if not row:return
    goals=json.loads(row[0])
    rows=db.execute("""SELECT game,json_extract(details,'$.hand') FROM game_details
        WHERE profile=? AND json_valid(details) AND json_extract(details,'$.task_id')=?
        AND NOT coalesce(json_extract(details,'$.manualStop'),0) ORDER BY rowid""",(pid,tid)).fetchall()
    if not rows:return
    order=[g for g,_ in rows]
    hands={h for _,h in rows if h}
    hand=next(iter(hands)) if len(hands)==1 else "Mixed" if hands else None
    counts={g:order.count(g) for g in goals}
    status="completed" if all(counts[g]>=goals[g] for g in goals) else "in_progress"
    db.execute("""UPDATE training_tasks SET completed=?,played_order=?,hand=?,status=?
        WHERE profile=? AND task_id=?""",(json.dumps(counts),json.dumps(order),hand,status,pid,tid))

def restore(path,pid,task):
    with closing(sqlite3.connect(path)) as db, db:
        issue(db,pid,task)
        progress(db,pid,task["task_id"])

def paired_days(db,pid):
    # Identical hand, device/calibration and channel. Retain latest eligible game per local day.
    groups={}
    for rid,g,day,raw in db.execute("""SELECT id,game,substr(finished,1,10),details FROM game_details
             WHERE profile=? AND source='USB' AND json_valid(details) ORDER BY finished,rowid""",(pid,)):
        try:
            d=json.loads(raw)
            ft=d["ft"]
            coach=d["coach"]
            if (g not in GAMES or d.get("manualStop") or ft.get("error") or ft["version"]!="FT-1"
                or ft["game_id"]!=g or coach["method"] not in ("local","deepseek") or coach.get("value") is None):
                continue
            hand,cal,config,version=json.loads(coach["signature"])
            if (hand!=d["hand"] or hand not in ("Left","Right") or len(cal)!=2 or not all(cal)
                or version!="FT-1.v1"):continue
            values=[m["value"] for m in ft["metrics"]]
            if len(values)!=(3 if g==GAMES[0] else 5) or not all(type(v) in (float,int) and 0<=v<=1e6 for v in values):continue
            key=(hand,json.dumps(cal),date.fromisoformat(day))
            groups.setdefault(key,{})[g]=(rid,config,values)
        except (KeyError,TypeError,ValueError,AttributeError):
            continue
    series={}
    for (hand,cal,day),games in groups.items():
        if len(games)!=2:continue
        a,b=[games[g] for g in GAMES]
        signature=json.dumps([json.loads(cal),a[1],b[1],"FT-1.v1"])
        series.setdefault((hand,signature),[]).append((day,[a[0],b[0]],a[2]+b[2]))
    return series

def monitor(db,pid):
    # Same transform, prior and two-day CUSUM as games/website/games/shared/monitor.js
    mu=(2.2703128327873348,4.295583571792588)
    scales=(.191203007203868,.2180252157078597)
    h=4.270103261458235
    model="SynLong V3 Mixed"
    for (hand,cal),days in paired_days(db,pid).items():
        sums=[0.,0.]
        prev=None
        n=0
        for day,ids,values in days:
            if prev is None or (day-prev).days!=1:
                last=0
                c=[0.,0.]
            prev=day
            a,b,_,d,e,f,g,k=values
            x=[.8*math.log1p(a)+.2*math.log1p(b),.4*math.log(d+10)+.35*math.log(e+10)+.25*math.log(f+10)+.003*g+.001*k]
            base=[(s+m)/(n+1) for s,m in zip(sums,mu)]
            z=[(v-r)/scale for v,r,scale in zip(x,base,scales)]
            c=[max(0,v+max(-3,min(3,t))-.65) for v,t in zip(c,z)]
            peak=max(c)
            status="confirmed" if min(last,peak)>h else "pending" if peak>h else None
            last=peak
            params=(pid,hand,cal,day.isoformat())
            refs=(n,json.dumps(base),json.dumps([s/n for s in sums]) if n else None,json.dumps(values),json.dumps(ids))
            old=db.execute("""SELECT id,sample_count,reference_values,personal_mean,metrics,pair_ids
                FROM patient_baselines WHERE profile=? AND hand=? AND calibration=? AND day=?""",params).fetchone()
            if not old or old[1:]!=refs:
                db.execute("""INSERT INTO patient_baselines(profile,hand,calibration,day,sample_count,reference_values,
                    personal_mean,metrics,pair_ids,algorithm) VALUES(?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(profile,hand,calibration,day) DO UPDATE SET sample_count=excluded.sample_count,
                    reference_values=excluded.reference_values,personal_mean=excluded.personal_mean,
                    metrics=excluded.metrics,pair_ids=excluded.pair_ids""",params+refs+(model,))
                bid=old[0] if old else db.execute("SELECT last_insert_rowid()").fetchone()[0]
                db.execute("DELETE FROM anomaly_records WHERE baseline_id=?",(bid,))
                if status:
                    channels=[name for name,v in zip(("force","timing"),c) if v>h]
                    db.execute("""INSERT INTO anomaly_records(baseline_id,anomaly_type,indicators,deviation,algorithm,warning_status)
                        VALUES(?,?,?,?,?,?)""",(bid,"cusum",json.dumps(channels),json.dumps(dict(z=z,c=c)),model,status))
            if (day-days[0][0]).days<15:
                n+=1
                sums=[s+v for s,v in zip(sums,x)]

def update(path,pid,tid=None):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if tid:progress(db,pid,tid)
        monitor(db,pid)

def self_report(path,pid,tid,fields):
    salt=os.urandom(16)
    rid=uuid4().hex
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        blob=seal(local_key(path,salt,create=True),"self:"+pid+":"+rid,fields)
        db.execute("INSERT INTO patient_self_reports(id,profile,task_id,salt,data) VALUES(?,?,?,?,?)",(rid,pid,tid,salt,blob))

def review(path,pid,tid,rid,facts,payload,choice,excluded,advice,targets):
    method="deepseek" if choice else "local"
    ident=(pid,tid,rid+":"+method)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM training_feedback WHERE profile=? AND task_id=? AND review_id=?",ident).fetchone():return
        salt=os.urandom(16)
        key=local_key(path,salt,create=True)
        owner=json.dumps(ident)
        analysis=seal(key,owner,dict(facts=facts,focus=choice["focus"] if choice else None))
        daily=seal(key,"daily:"+owner,payload["options"][choice["next"] if choice else 0])
        perf=json.dumps(dict(valid=len(payload["valid_rounds"]),excluded=excluded))
        db.execute("""INSERT INTO training_feedback(profile,task_id,review_id,method,performance,analysis,trend,daily_advice,salt)
            VALUES(?,?,?,?,?,?,?,?,?)""",ident+(method,perf,analysis,json.dumps(payload["history"]),daily,salt))
        counts=json.dumps(targets) if targets else None
        db.execute("""INSERT INTO game_advice(profile,task_id,review_id,games,rounds,game_order,reason,method)
            VALUES(?,?,?,?,?,?,?,?)""",ident+(json.dumps(list(targets or {})),counts,json.dumps(list(targets)) if targets else None,advice,"local"))

