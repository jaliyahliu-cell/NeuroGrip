import json
from base64 import b64encode
from html import escape
import math
import csv
import io
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path
from uuid import uuid4
from ui import api, heading, stats, mast, hero, panel, note
from urllib.parse import urlsplit

import re
import altair as alt
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(page_title="NeuroGrip | Practice & games", layout="wide", initial_sidebar_state="auto")
DB = Path(__file__).with_name("live.sqlite3")
HZ, CYCLE, REPS = 5, 8, 3
DURATION = CYCLE * REPS
LOW, HIGH = 40, 60
s = st.session_state


def query(sql, args=()):
    with closing(sqlite3.connect(DB)) as db, db:
        return db.execute(sql, args).fetchall()


query("""CREATE TABLE IF NOT EXISTS sessions
         (id TEXT PRIMARY KEY, profile TEXT, finished TEXT, mode TEXT, samples TEXT)""")
s.setdefault("page", "Home")
if s.page == "AI Coach":
    s.page = "AI Assistant"
s.setdefault("profile", "")


def metrics(values):
    holds = [v for i, v in enumerate(values) if 2 <= (i / HZ) % CYCLE < 6]
    if not holds:
        return "—", "—"
    pct = sum(LOW <= v <= HIGH for v in holds) / len(holds)
    return f"{pct:.0%}", f"{sum(holds)/len(holds):.1f}%"


def trace(values):
    data = alt.Data(values=[dict(t=i/HZ, force=v) for i, v in enumerate(values)])
    x = alt.X("t:Q", scale=alt.Scale(domain=[0, DURATION]),
              axis=alt.Axis(title="Seconds", values=list(range(0, 25, 4)), grid=False))
    y = alt.Y("force:Q", scale=alt.Scale(domain=[0, 100]),
              axis=alt.Axis(title="Grip (%)", values=[0,20,40,60,80,100]))
    bands = alt.Chart(alt.Data(values=[
        dict(t=r*CYCLE+2, end=r*CYCLE+6, force=LOW, top=HIGH) for r in range(REPS)
    ])).mark_rect(color="#ace8da").encode(x=x, x2="end:Q", y=y, y2="top:Q")
    line = alt.Chart(data).mark_line(color="#155dcc", strokeWidth=3.4).encode(x=x, y=y)
    plot = bands + line
    if values:
        dot = alt.Chart(alt.Data(values=[dict(t=(len(values)-1)/HZ, force=values[-1])]))
        plot += dot.mark_circle(size=100, color="#155dcc", opacity=1).encode(x=x, y=y)
    plot = plot.properties(height=190).configure_view(stroke=None).configure_axis(
        labelFontSize=13, titleFontSize=13, titleColor="#48637a", labelColor="#48637a",
        titlePadding=10, gridColor="#e8eff5", domain=False, ticks=False)
    st.altair_chart(plot, use_container_width=True, theme=None)


def go(page):
    s.page = page
    st.rerun()


def start(mode):
    s.device_id = device["device_id"]
    s.control_channel = device["channel"]
    s.run_id = uuid4().hex
    s.mode = mode
    s.samples = []

    s.lost = False
    s.paused = False
    s.elapsed = 0
    s.started = time.monotonic()
    go("Live")


def finish():
    query("INSERT OR IGNORE INTO sessions(id,profile,finished,mode,samples,channel) VALUES(?,?,?,?,?,?)",
          (s.run_id, s.profile, datetime.now().isoformat(timespec="seconds"),
           s.mode, json.dumps(s.samples),s.control_channel))
    s.report_id = s.run_id
    go("Report")


profile_bar=components.declare_component("profile_bar",path=str(Path(__file__).with_name("profile_bar")))
with st.container(key="userbar"):
    brand,account=st.columns([1,1.25],vertical_alignment="center")
    with brand:
        mast("Hand practice")
    with account:
        identity=profile_bar(key="account_bar",busy=s.page=="Live")
if identity is None:
    st.stop()
if identity.get("temporary"):
    st.caption("Browser storage unavailable. Your profile will only last for this visit.")
code=identity.get("profile","")
profile=code if re.fullmatch(r"[A-Za-z0-9_-]{1,32}",code) else ""

@st.fragment(run_every=0.2)
def live():
    elapsed = s.elapsed if s.paused else s.elapsed + time.monotonic() - s.started
    n = min(int(elapsed*HZ)+1, DURATION*HZ)
    if not s.paused and n>len(s.samples):
        try:
            sample=api("/api/sensors/practice",dict(first=len(s.samples),last=n-1,
                       device_id=s.device_id))
            s.samples.extend(sample["values"])
        except OSError:
            s.elapsed=len(s.samples)/HZ
            s.paused=True
            s.lost=True
            st.rerun()
    if s.get("lost"):
        st.warning("Input interrupted. After reconnecting or recalibrating, discard this run and start a new one.")
        return
    if not s.samples:
        st.info("Paused before the first reading.")
        return
    if elapsed >= DURATION:
        finish()
        return
    x = elapsed % CYCLE
    value = s.samples[-1]
    if s.paused:
        cue, hint = "Paused", "Resume when you are ready."
    elif x < 2:
        cue, hint = "Increase grip", "Move toward the green band."
    elif x < 6:
        cue = "Hold steady" if LOW <= value <= HIGH else ("Below target" if value < LOW else "Above target")
        hint = "The target is 40–60% during each hold."
    else:
        cue, hint = "Release", "Return to the resting position."
    heading(f"{s.profile} / {s.mode} · Round {int(elapsed//CYCLE)+1} of 3", cue, hint)
    stats(("Grip", f"{value:.0f}%"), ("Time left", f"{math.ceil(DURATION-elapsed)} s"),
          ("In target", metrics(s.samples)[0]))
    st.progress(elapsed/DURATION)
    trace(s.samples)


def toggle():
    if s.paused:
        s.lost=False
        s.started = time.monotonic()
    else:
        s.elapsed += time.monotonic() - s.started
    s.paused = not s.paused


GAMES = {"balloon_flight":"Balloon Flight", "rhythm_training":"Rhythm Training"}


game_panel = components.declare_component("game_panel", path=str(Path(__file__).with_name("game_panel")))
query("""CREATE TABLE IF NOT EXISTS game_details (
    id TEXT PRIMARY KEY, profile TEXT, game TEXT, source TEXT, finished TEXT,
    score INTEGER, seconds REAL, metric REAL, details TEXT, samples TEXT)""")


def saved_games():
    rows = query("""SELECT id,game,source,finished,score,seconds,metric FROM game_details
                     WHERE profile=? AND source='Practice'""", (s.profile,))
    games = [dict(session_id=i, game_id=g, source=m, finished=d, score=score,
                  duration_s=secs, accuracy_pct=pct) for i,g,m,d,score,secs,pct in rows]
    try:
        games.extend(dict(r, source="USB") for r in api(f"/api/users/{s.profile}/games"))
    except (OSError, ValueError):
        st.warning("USB history is unavailable. Check the game service.")
    return games


def save_game(record):
    source = "USB" if s.game_sid else "Practice"
    query("""INSERT OR IGNORE INTO game_details VALUES (?,?,?,?,datetime('now','localtime'),?,?,?,?,?)""",
          (s.game_sid or record["id"],s.profile,s.game_id,source,record["score"],record["seconds"],
           record["metric"],json.dumps(record["details"]),json.dumps(record["samples"])))
    s.saved_game = record["id"]


def game_report(row):
    balloon = row["game_id"] == "balloon_flight"
    metric = f'{row["accuracy_pct"]:g}' + ("" if balloon else "%")
    stats(("Score",row["score"]),("Hold score" if balloon else "Accuracy",metric),
          ("Duration",f'{row["duration_s"]:.1f} s'))
    data = query("SELECT details,samples FROM game_details WHERE id=? AND profile=? AND source=?",
                 (row["session_id"],s.profile,row["source"]))
    if not data:
        return
    details, samples = map(json.loads, data[0])
    fields = [("holdSeconds","Time in range"," s"),("maxCombo","Best streak",""),
              ("meanErrorMs","Mean timing error"," ms"),("holdStability","Hold stability","")]
    st.caption("   ·   ".join(f"{label} {details[k]}{unit}" for k,label,unit in fields if details.get(k) is not None))
    if samples:
        start=samples[0]["t"]
        span=max(.01,samples[-1]["t"]-start)
        points=" ".join(f'{(v["t"]-start)*800/span:.1f},{104-100*v["pressure"]:.1f}' for v in samples)
        svg=f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 108" preserveAspectRatio="none">
        <path d="M0 4H800M0 54H800M0 104H800" stroke="#dbe6ef" fill="none"/>
        <polyline points="{points}" stroke="#155acc" stroke-width="2.5" fill="none"/></svg>"""
        image=b64encode(svg.encode()).decode()
        st.html(f'<div style="color:#516880;font-size:14px">Input level · 0–100%<img alt="Input over time" style="display:block;width:100%;height:116px;margin:6px 0" src="data:image/svg+xml;base64,{image}"><span>{start:.1f} s</span><span style="float:right">{samples[-1]["t"]:.1f} s</span></div>')


def navigate(page):
    if s.page == "Game" and s.get("game_sid"):
        try:
            api("/api/games/sessions/"+s.game_sid+"/exit", {})
        except OSError:
            st.warning("Game service unavailable. Check History for saved results.")
    go(page)


if profile!=s.profile:
    for field in list(s):
        if field not in ("account_bar","page","game_sid"):
            del s[field]
    s.profile=profile
    navigate("Home")


with st.container(key="topnav"):
    items=[("Home","home"),("Practice","exercise"),("Games","sports_esports"),("History","history"),("AI Assistant","forum")]
    current={"Game":"Games","Live":"Practice","Report":"History"}.get(s.page,s.page)
    for col,(dest,icon) in zip(st.columns(len(items)),items):
        if col.button(dest,icon=f":material/{icon}:",key="nav"+dest,disabled=s.page=="Live",
                      type="primary" if current==dest else "secondary",use_container_width=True):
            navigate(dest)


@st.fragment(run_every=2)
def connection():
    try:
        usb=api("/api/usb/status")
    except OSError:
        st.error("Connection service unavailable. Please restart NeuroGrip.")
        return
    if usb["ready"]:
        note("Connected","Your NG1 ball is sending live grip readings.","good")
    elif usb["receiving"]:
        note("Calibration needed","Ask your team to set Rest and Held in the developer console, then release the ball.","wait")
    elif usb["open"]:
        note("Waiting for a reading","The USB cable is connected. Check that the ball is sending data.","wait")
    elif usb["saved"]:
        note("Disconnected","Plug in your ball, then select Connect.")
    else:
        note("Setup needed","Plug in your ball with a USB data cable. Ask your team to complete the first connection.")
    if usb["saved"]:
        if st.button("Disconnect" if usb["open"] else "Connect",use_container_width=True):
            try:
                api("/api/usb/"+("disconnect" if usb["open"] else "reconnect"),{})
                st.rerun()
            except OSError:
                st.warning("Check that the ball is connected to the correct USB port.")


if s.page=="AI Assistant":
    from coach import coach
    coach(query,metrics)
    st.stop()

if s.page=="Home":
    with st.container(key="homeLayout"):
        main,aside=st.columns([2,1])
    with main:
        hero()
        with st.container(key="practicebar"):
            device_status,launch=st.columns([2.2,1],vertical_alignment="center")
            with device_status:
                connection()
            with launch:
                if st.button("Start practice",icon=":material/arrow_forward:",key="homePractice",disabled=not s.profile,type="primary",use_container_width=True):
                    go("Practice")
        latest=query("SELECT id,finished,samples FROM sessions WHERE profile=? ORDER BY finished DESC LIMIT 1",
                     (s.profile,)) if s.profile else []
        score=avg=duration="—"
        summary="Complete a practice session to see your results." if s.profile else "Sign in above to see your results."
        feedback="Feedback will appear here after your session has been analysed."
        if latest:
            sid,date,raw=latest[0]
            values=json.loads(raw)
            score,avg=metrics(values)
            duration=f"{len(values)/HZ:g} s"
            summary="Force control · "+date[:16].replace("T"," ")
            reviews=query("SELECT body FROM reports WHERE id=? ORDER BY module",(sid,)) if query("SELECT name FROM sqlite_master WHERE name='reports'") else []
            if reviews:
                feedback="\n\n".join(body for body, in reviews)
        fill=score if score!="—" else "0%"
        st.html(f"""<div class="ng-summary"><h2>Latest practice</h2>{escape(summary)}</div>
        <div class="ng-insights">
        <div><h3>Training score</h3><div class="ng-ring" style="--fill:{fill}"><b>{score}</b></div>
        Time in target during holds</div>
        <div><h3>Training data</h3>Mean grip during hold<strong>{avg}</strong>Duration<strong>{duration}</strong></div>
        <div><h3>Personalised feedback</h3><div class="ng-feedback">{escape(feedback)}</div></div></div>""")
        with st.container(key="homeLinks"):
            if st.button("Open AI Assistant",icon=":material/forum:",use_container_width=True):
                go("AI Assistant")
            if latest and st.button("View session report",icon=":material/arrow_forward:",key="latestReport"):
                s.report_id=sid
                go("Report")
    with aside:
        hand=b64encode(Path(__file__).with_name("hand.svg").read_bytes()).decode()
        st.html(f"""<section class="ng-anatomy">
        <div><div class="eyebrow">Right hand · Palm view</div>
        <h2>Hand anatomy</h2>
        <dl>
        <dt>Median nerve</dt><dd>Thumb, index finger, middle finger and the thumb side of the ring finger.</dd>
        <dt>Ulnar nerve</dt><dd>Little finger and the adjacent side of the ring finger.</dd>
        <dt>Hand bones</dt><dd>Phalanges, metacarpals and carpals.</dd>
        </dl>
        <a href="https://www.ncbi.nlm.nih.gov/sites/books/NBK547684/" target="_blank" rel="noopener noreferrer">Anatomy reference ↗</a></div>
        <figure><img alt="Right palm with blue bones, amber median nerve branches and teal ulnar nerve branches." src="data:image/svg+xml;base64,{hand}">
        <figcaption>Simplified illustration · Selected sensory branches</figcaption></figure></section>""")
    st.stop()

try:
    device=api("/api/device/status")
except (OSError,ValueError):
    device={"connected":False}
if not s.profile:
    if st.button("Back home"): go("Home")
    note("Profile required","Sign in above with your profile ID to open this section.")
    st.stop()
if s.page == "Games":
    source = "USB" if device["connected"] else "Practice"
    if device.get("receiving") and not device["connected"]:
        st.info("NG1 data detected. Complete calibration and release the ball to enable USB play. Until then, games use on-screen controls.")
        if st.button("Refresh input"):
            st.rerun()
    heading(source + " mode", "Rehabilitation games", "Use your calibrated ball." if device["connected"] else
            "Use the keyboard or on-screen controls. Completed rounds appear in History as Practice.")
    records = saved_games()
    for column, (gid,title), text in zip(st.columns(2),GAMES.items(),
            ["Lift the balloon and spend three seconds in the target zone.",
             "Squeeze on the beat and release at the end of each long note."]):
        with column, st.container(border=True,key="card_"+gid):
            cover=b64encode(Path(__file__).with_name(gid+".svg").read_bytes()).decode()
            st.html(f'<img style="width:100%;border-radius:14px" alt="" src="data:image/svg+xml;base64,{cover}">')
            st.subheader(title)
            st.write(text)
            scores = [r["score"] for r in records if r["game_id"]==gid and r["source"]==source]
            st.caption(f"{source}   ·   {len(scores)} completed   ·   Best score {max(scores,default='—')}")
            if st.button("Play "+title, type="primary",use_container_width=True):
                s.game_id,s.game_sid,s.saved_game,s.round_key=gid,None,None,uuid4().hex
                if device["connected"]:
                    try:
                        s.game_sid=api("/api/games/sessions",dict(user_id=s.profile,game_id=gid))["session_id"]
                    except OSError:
                        st.error("Could not start a USB session. Check the connection.")
                        st.stop()
                go("Game")
    if st.button("View history",icon=":material/history:"):
        go("History")
elif s.page == "Game":
    if "round_key" not in s:
        navigate("Games")
    host=urlsplit(st.context.url or "").hostname or "127.0.0.1"
    url=f"http://{host}:8008/games/standalone.html?game={s.game_id}"
    if s.game_sid:
        url+="&session_id="+s.game_sid
    with st.container(key="gamebar"):
        back, mode = st.columns([1, 3], vertical_alignment="center")
        if back.button("Back to games", icon=":material/arrow_back:", use_container_width=True):
            navigate("Games")
        mode.write("**USB** · Calibrated ball" if s.game_sid else "**Practice** · Keyboard or on-screen controls")
    event=game_panel(url=url,saved=s.saved_game,key=s.round_key,default=None)
    if event:
        record=event.get("record")
        if record and record["id"]!=s.saved_game:
            save_game(record)
            if event["action"]!="history":
                st.rerun()
        if event["action"]=="history":
            navigate("History")
elif s.page == "Live":
    with st.container(border=True):
        live()
        a,b = st.columns(2)
        a.button("Resume" if s.paused else "Pause", on_click=toggle, use_container_width=True)
        if b.button("Stop & discard", use_container_width=True):
            go("Practice")
elif s.page == "Practice":
    heading("Practice / USB","Force control","Three timed rounds with a live grip trace.")
    stats(("Duration","24 sec"),("Each round","2 · 4 · 2 sec"),("Hold target","40–60%"))
    st.caption("Build for 2 seconds, hold for 4, then release for 2.")
    if device["connected"]:
        note("Connected","Your grip ball is ready.","good")
    else:
        note("Ball not ready","Check the USB connection and calibration, then refresh.")
    if st.button("Start practice",disabled=not device["connected"],type="primary",use_container_width=True):
        start("USB")
    if st.button("Refresh connection"):
        st.rerun()
    if st.button("Home"):
        go("Home")
elif s.page == "History":
    heading(s.profile, "Session history", "Select a session to review your results. Practice uses on-screen or keyboard input.")
    entries = saved_games()
    for rid,date,mode,raw,channel in query("SELECT id,finished,mode,samples,channel FROM sessions WHERE profile=?",(s.profile,)):
        entries.append(dict(session_id=rid,finished=date.replace("T"," "),source=mode,
                            game_id="force",channel=channel,duration_s=DURATION,raw=raw))
    entries.sort(key=lambda r:r["finished"],reverse=True)
    stats(("Sessions",len(entries)),("USB",sum(r["source"]=="USB" for r in entries)),
           ("Practice",sum(r["source"]=="Practice" for r in entries)))
    titles = {**GAMES,"force":"Force control"}
    a,b=st.columns(2)
    activity=a.selectbox("Activity",["All activities",*titles.values()])
    source=b.selectbox("Input",["All inputs","USB","Practice"])
    shown=[r for r in entries if activity in ("All activities",titles[r["game_id"]]) and source in ("All inputs",r["source"])]
    if not shown:
        note("No matching sessions" if entries else "No sessions yet",
             "Try a different activity or input." if entries else "Finish a game or a force control session to see it here.")
    for row in shown:
        title=titles[row["game_id"]]
        control={"hall_raw":"Hall","fsr_raw":"FSR"}.get(row.get("channel"))
        if control:
            title+=" · "+control
        if row["game_id"]=="force":
            summary=metrics(json.loads(row["raw"]))[0]+" in target"
        else:
            summary=f'Score {row["score"]}'
        with st.expander(f'**{title}**   ·   {row["source"]}   ·   {summary}   ·   {row["finished"][:16]}'):
            if row["game_id"]=="force":
                if st.button("View report",key=row["session_id"]):
                    s.report_id=row["session_id"]
                    go("Report")
            else:
                game_report(row)
    if st.button("Go to games",icon=":material/sports_esports:"):
        go("Games")

else:
    date, mode, raw = query("SELECT finished,mode,samples FROM sessions WHERE id=? AND profile=?",
                            (s.report_id, s.profile))[0]
    values = json.loads(raw)
    pct, avg = metrics(values)
    with st.container(border=True):
        heading(f"{s.profile} / {mode} · Saved locally", "Session report", f"{date.replace('T',' ')} · Force control · 24 seconds")
        stats(("Time in target",pct), ("Mean grip during hold",avg), ("Rounds","3 / 3"))
        trace(values)
        st.write(f"The blue line stayed in the green band for **{pct}** of the hold time. Build and release phases are excluded.")
        a,b = st.columns(2)
        if a.button("New session", type="primary", use_container_width=True):
            go("Practice")
        if b.button("History", use_container_width=True):
            go("History")
    with st.container(border=True):
        rows=query("SELECT module,model,body FROM reports WHERE id=?",(s.report_id,)) if query("SELECT name FROM sqlite_master WHERE name='reports'") else []
        if not rows:
            st.caption("No external model results received for this session.")
        for module,model,body in rows:
            st.text(module.upper()+" · "+model)
            st.text(body)
        stream=io.StringIO()
        writer=csv.writer(stream)
        writer.writerow(["session_id","mode","time_s","round","phase","grip_pct"])
        for i,y in enumerate(values):
            t=i/HZ
            phase="build" if t%8<2 else ("hold" if t%8<6 else "release")
            writer.writerow([s.report_id, mode, t, int(t//8)+1, phase,y])
        st.download_button("Download grip CSV",stream.getvalue(),file_name=f"force-{s.report_id}.csv",mime="text/csv")
st.caption("NeuroGrip · Training scores and input levels are for practice only.")

