import json
from base64 import b64encode
import csv
import io
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4
from ui import api, heading, stats, mast, hero, panel, note
from urllib.parse import urlsplit

import re
import altair as alt
import streamlit as st
import round_goals
import training_bridge
import training_store
import streamlit.components.v1 as components

st.set_page_config(page_title="NeuroGrip | Hand training", layout="wide", initial_sidebar_state="auto")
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
if s.page in ("Practice","Live"):
    s.page="Games"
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
    s.pop("patient_saved",None)
    s.page = page
    st.rerun()


profile_bar=components.declare_component("profile_bar",path=str(Path(__file__).with_name("profile_bar")))
with st.container(key="userbar"):
    brand,account=st.columns([1,1.25],vertical_alignment="center")
    with brand:
        mast("Hand training")
    with account:
        identity=profile_bar(key="account_bar")
if identity is None:
    st.stop()
if identity.get("temporary"):
    st.caption("Browser storage unavailable. Your profile will only last for this visit.")
code=identity.get("profile","")
profile=code if re.fullmatch(r"[A-Za-z0-9_-]{1,32}",code) else ""

GAMES = {"balloon_flight":"Balloon Flight", "rhythm_training":"Rhythm Training"}


game_panel = components.declare_component("game_panel", path=str(Path(__file__).with_name("game_panel")))
query("""CREATE TABLE IF NOT EXISTS game_details (
    id TEXT PRIMARY KEY, profile TEXT, game TEXT, source TEXT, finished TEXT,
    score INTEGER, seconds REAL, metric REAL, details TEXT, samples TEXT)""")


query("""CREATE TABLE IF NOT EXISTS ft_pairs (
    balloon TEXT UNIQUE, rhythm TEXT UNIQUE, total INTEGER)""")


from coach import init_chat
import patients
init_chat(DB)
patients.init(DB)
training_store.init(DB)


def ft_rounds():
    rows=query("""SELECT d.id,d.game,d.source,d.finished,json_extract(d.details,'$.hand'),
                  json_extract(d.details,'$.visit'),json_extract(d.details,'$.ft.score'),p.total,r.channel,r.device_id
                  FROM game_details d LEFT JOIN ft_pairs p ON d.id=p.balloon OR d.id=p.rhythm
                  LEFT JOIN game_runs r ON d.source='USB' AND r.session_id=d.id AND r.user_id=d.profile AND r.game_id=d.game
                  WHERE d.profile=? AND json_extract(d.details,'$.ft.version')='FT-1'
                  AND (d.source='Practice' OR r.state='finished')
                  ORDER BY d.finished DESC,d.rowid DESC""",(s.profile,))
    return [dict(zip(("id","game","source","date","hand","visit","score","total","channel","device"),r)) for r in rows]


def latest_ft():
    rows=ft_rounds() if s.profile else []
    if not rows:
        return ""
    r=rows[0]
    return f"FT-1 · {GAMES[r['game']]} · {r['hand']} hand · {input_name(r['source'])} · {r['date'][:16]} · {r['score']}/100"


def pair_report():
    groups={}
    for r in ft_rounds():
        if r["total"] is None:
            key=(r["visit"],r["hand"],r["source"],r["date"][:10],r["channel"],r["device"])
            groups.setdefault(key,{}).setdefault(r["game"],r)
    for (visit,hand,source,date,channel,device),games in groups.items():
        if len(games)!=2:
            continue
        a,b=[games[g] for g in GAMES]
        with st.expander(f"Combine FT-1 scores · {hand} hand · {input_name(source)} · {date}"):
            st.write(f"Balloon Flight {a['date'][11:]} · {a['score']}/100   |   Rhythm Training {b['date'][11:]} · {b['score']}/100")
            k=a["id"]+":"+b["id"]
            confirmed=st.checkbox("I used the same hand and input for both rounds in one session.",key="confirm"+k)
            if st.button("Save combined score",key="pair"+k,disabled=not confirmed):
                query("INSERT OR IGNORE INTO ft_pairs VALUES (?,?,?)",
                      (a["id"],b["id"],(a["score"]+b["score"]+1)//2))
                st.rerun()


def input_name(source):
    return "On-screen" if source=="Practice" else source


def saved_games(local=False):
    rows = query("""SELECT id,game,source,finished,score,seconds,metric FROM game_details
                     WHERE profile=? AND source='Practice'""", (s.profile,))
    games = [dict(session_id=i, game_id=g, source=m, finished=d, score=score,
                  duration_s=secs, accuracy_pct=pct) for i,g,m,d,score,secs,pct in rows]
    if local:
        if query("SELECT name FROM sqlite_master WHERE type='table' AND name='game_runs'"):
            columns={r[1] for r in query("PRAGMA table_info(game_runs)")}
            channel="channel" if "channel" in columns else "NULL"
            rows=query(f"""SELECT session_id,game_id,finished,score,duration_s,accuracy_pct,{channel}
                           FROM game_runs WHERE user_id=? AND state='finished'""",(s.profile,))
            games.extend(dict(session_id=i,game_id=g,source="USB",finished=d,score=score,
                              duration_s=secs,accuracy_pct=pct,channel=ch)
                         for i,g,d,score,secs,pct,ch in rows)
        return games
    try:
        games.extend(dict(r, source="USB") for r in api(f"/api/users/{s.profile}/games"))
    except (OSError, ValueError):
        st.warning("USB history is unavailable. Check the game service.")
    return games


def save_game(record):
    source = "USB" if s.game_sid else "Practice"
    record["details"].update(hand=s.training_hand,visit=s.visit)
    sid=s.game_sid or record["id"]
    existing=query("SELECT details FROM game_details WHERE id=? AND profile=?",(sid,s.profile))
    if existing:
        s.saved_game=record["id"]
        s.round_feedback=json.loads(existing[0][0]).get("coach",{}).get("text","")
        return
    try:
        result=training_bridge.attach(query,s.profile,sid,s.game_id,source,record["details"],s.get("feedback_opt_in",False))
    except Exception:
        result=dict(text="本局分析暂不可用，游戏成绩已保留。",method="invalid")
    plan=round_goals.current(s)
    if (plan and s.game_id in plan["finished"] and not record.get("manualStop")
            and not record["details"].get("manualStop")
            and len(plan["finished"][s.game_id])<plan["targets"][s.game_id]):
        record["details"]["task_id"]=plan.setdefault("task_id",uuid4().hex)
    record["details"]["coach"]=result
    s.round_feedback=result["text"]
    query("""INSERT OR IGNORE INTO game_details VALUES (?,?,?,?,datetime('now','localtime'),?,?,?,?,?)""",
          (s.game_sid or record["id"],s.profile,s.game_id,source,record["score"],record["seconds"],
           record["metric"],json.dumps(record["details"]),json.dumps(record["samples"])))
    s.saved_game = record["id"]
    if not record.get("manualStop") and not record["details"].get("manualStop"):
        round_goals.completed(s,s.game_id,s.game_sid or record["id"])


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
    feedback=details.get("coach")
    if feedback:
        st.info(feedback["text"])
        st.caption({"deepseek":"DeepSeek 选句","local":"本机分析","invalid":"未纳入对比"}.get(feedback["method"],"")+
                   " · 可比历史局数 "+str(feedback.get("prior_count",0))+" · 仅描述游戏表现")
    ft=details.get("ft")
    if ft:
        st.caption(f"FT-1 · {details['hand']} hand · {input_name(row['source'])}")
        if ft.get("error"):
            st.info("FT-1 unavailable. Check the signal and complete a full round.")
        else:
            names=["Hold variability","Target RMSE","Outside target"] if balloon else [
                "Grip timing error","Grip timing variation","Release timing error","Miss rate","Incomplete holds"]
            total=query("SELECT total FROM ft_pairs WHERE balloon=? OR rhythm=?", (row["session_id"],)*2)
            st.write(f"**FT-1 score   {ft['score']}/100**" + (f"   ·   Combined score {total[0][0]}/100" if total else ""))
            for name,m in zip(names,ft["metrics"]):
                unit=" pp" if "百分点" in m["unit"] else m["unit"]
                value="Incomplete" if m["value"] is None else f"{m['value']:.2f}{unit}"
                st.caption(f"{name}   ·   {value}   ·   {m['score']:.0f}/100")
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
    items=[("Home","home"),("Games","sports_esports"),("History","history"),("AI Assistant","forum")]
    current={"Game":"Games","Report":"History"}.get(s.page,s.page)
    for col,(dest,icon) in zip(st.columns(len(items)),items):
        if col.button(dest,icon=f":material/{icon}:",key="nav"+dest,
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
    coach(query,metrics,latest_ft(),DB)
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
                if st.button("Open games",icon=":material/arrow_forward:",key="homeGames",disabled=not s.profile,type="primary",use_container_width=True):
                    go("Games")
        latest=query("""SELECT game,finished,score,seconds,metric FROM game_details
                        WHERE profile=? ORDER BY finished DESC,rowid DESC LIMIT 1""",
                     (s.profile,)) if s.profile else []
        if latest:
            game,date,score,seconds,metric=latest[0]
            panel("game",f"Latest game · {GAMES[game]} · {date[:16]}")
            balloon=game=="balloon_flight"
            stats(("Score",score),("Hold score" if balloon else "Accuracy",
                  f"{metric:g}" if balloon else f"{metric:g}%"),("Duration",f"{seconds:.1f} s"))
        else:
            note("Latest game","Finish a game to see your results." if s.profile else "Sign in above to see your results.")
        if last_game:=latest_ft():
            st.write(last_game)
        with st.container(key="homeLinks"):
            if st.button("Open AI Assistant",icon=":material/forum:",use_container_width=True):
                go("AI Assistant")
            if s.profile and st.button("View history",icon=":material/history:"):
                go("History")
            host=urlsplit(st.context.url or "").hostname or "127.0.0.1"
            st.link_button("模型演示中心 · 60 天模拟",f"http://{host}:8010/games/website/demo.html?platform=1",icon=":material/monitoring:",use_container_width=True)
    with aside:
        anatomy=Path(__file__).with_name("anatomy.html").read_text(encoding="utf-8")
        hand=Path(__file__).with_name("hand.svg").read_text(encoding="utf-8")
        components.html(anatomy.replace("HAND_ART",hand),height=614)
    st.stop()

try:
    device=api("/api/device/status")
except (OSError,ValueError):
    device={"connected":False}
if not s.profile:
    if st.button("Back home"): go("Home")
    note("Profile required","Sign in above with your profile ID to open this section.")
    st.stop()
if s.page in ("Games","Game") and s.get("demo_paused"):
    st.warning("当前演示任务已暂停，请返回 AI Assistant 查看提示。")
    st.stop()
if s.page in ("Games","History"):
    host=urlsplit(st.context.url or "").hostname or "127.0.0.1"
    tools=f"http://{host}:8010/games/website/games/shared"
    with st.container(border=True):
        a,b=st.columns(2)
        a.link_button("握力测量 · 模拟",f"{tools}/calibration.html#profile={s.profile}",use_container_width=True)
        b.link_button("压力曲线与长期监测",f"{tools}/game.html?report=1#profile={s.profile}",use_container_width=True)
        st.caption("曲线按当前档案保存在此浏览器。请固定浏览器和端口，定期导出。模拟测量不替代 USB 校准。")
if s.page == "Games":
    round_goals.render_progress(s)
    source = "USB" if device["connected"] else "Practice"
    if device.get("receiving") and not device["connected"]:
        st.info("NG1 data detected. Complete calibration and release the ball to enable USB play. Until then, games use on-screen controls.")
        if st.button("Refresh input"):
            st.rerun()
    heading(source + " mode", "Rehabilitation games", "Use your calibrated ball." if device["connected"] else
            "Use the keyboard or on-screen controls. Completed rounds appear in History under On-screen.")
    s.setdefault("visit",uuid4().hex)
    left,right=st.columns([2,1],vertical_alignment="bottom")
    hand=left.selectbox("Training hand",["Left","Right"],index=["Left","Right"].index(s.training_hand) if s.get("training_hand") else None,
                        placeholder="Select a hand",disabled=bool(s.get("training_hand")))
    if right.button("New session",use_container_width=True):
        s.visit=uuid4().hex
        s.training_hand=None
        st.rerun()
    st.caption("Play both games in this session to compare FT-1 scores in History. Start a new session to switch hands.")
    use_model=False
    if source=="USB":
        use_model=st.checkbox("本次进入游戏后，允许每局将候选反馈句发给 DeepSeek 选句（含左右手和表现摘要，可能收费）。默认仅本机分析。",key="feedback_permission")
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
            if st.button("Play "+title, type="primary",use_container_width=True,disabled=not hand):
                s.training_hand=hand
                s.feedback_opt_in=use_model
                s.round_feedback=""
                s.game_id,s.game_sid,s.saved_game,s.round_key=gid,None,None,uuid4().hex
                if device["connected"]:
                    try:
                        s.game_sid=api("/api/games/sessions",dict(user_id=s.profile,game_id=gid))["session_id"]
                    except OSError:
                        st.error("Could not start a USB session. Check the connection.")
                        st.stop()
                s.initial_sid=s.game_sid
                s.replay_reply=None
                go("Game")
    if st.button("View history",icon=":material/history:"):
        go("History")
elif s.page == "Game":
    if "round_key" not in s:
        navigate("Games")
    host=urlsplit(st.context.url or "").hostname or "127.0.0.1"
    url=f"http://{host}:8010/games/standalone.html?game={s.game_id}"
    # Keep the iframe (and its unlocked audio context) alive across USB rounds.
    initial_sid=s.get("initial_sid",s.game_sid)
    if initial_sid:
        url+="&session_id="+initial_sid
    url+="#profile="+s.profile
    with st.container(key="gamebar"):
        back, mode = st.columns([1, 3], vertical_alignment="center")
        if back.button("Back to games", icon=":material/arrow_back:", use_container_width=True):
            navigate("Games")
        mode.write("**USB** · Calibrated ball" if s.game_sid else "**On-screen** · Keyboard or on-screen controls")
    reply=s.get("replay_reply")
    active=round_goals.current(s)
    if active and all(len(active["finished"][g])>=n for g,n in active["targets"].items()):
        if st.button("全部任务已完成 · 查看综合反馈",key="final_review"):
            navigate("AI Assistant")
    event=game_panel(url=url,saved=s.saved_game,replay=reply,feedback=s.get("round_feedback",""),key=s.round_key,default=None)
    if event:
        record=event.get("record")
        if record and record["id"]!=s.saved_game:
            save_game(record)
            training_store.update(DB,s.profile,record["details"].get("task_id"))
            if event["action"]=="save":
                st.rerun()
        if (event["action"]=="replay" and s.game_sid and event.get("sid")==s.game_sid
                and event.get("request") and event["request"]!=(reply or {}).get("request")):
            response={"request":event["request"]}
            try:
                previous=api("/api/games/config/"+s.game_sid)
                if previous["state"] not in ("finished","exited"):
                    response["error"]="上一局还未保存，请稍后重试。"
                else:
                    s.game_sid=api("/api/games/sessions",dict(user_id=s.profile,game_id=s.game_id))["session_id"]
                    response["sid"]=s.game_sid
            except OSError:
                response["error"]="未能新建本局，请检查 USB 连接和校准后重试。"
            s.replay_reply=response
            st.rerun()
        if event["action"]=="history":
            navigate("History")
elif s.page == "History":
    from patient_ui import history_section
    heading("Profile ID · "+s.profile, "History", "Review training, rehab records and AI chats, or export selected data.")
    entries = saved_games(local=True)
    for rid,date,mode,raw,channel in query("SELECT id,finished,mode,samples,channel FROM sessions WHERE profile=?",(s.profile,)):
        entries.append(dict(session_id=rid,finished=date.replace("T"," "),source=mode,
                            game_id="force",channel=channel,duration_s=DURATION,raw=raw))
    entries.sort(key=lambda r:r["finished"],reverse=True)
    stats(("Sessions",len(entries)),("USB",sum(r["source"]=="USB" for r in entries)),
           ("Games",sum(r["game_id"] in GAMES for r in entries)))
    if not history_section(DB,query,entries,metrics):
        st.stop()
    pair_report()
    titles = {**GAMES,"force":"Force control"}
    a,b=st.columns(2)
    activity=a.selectbox("Activity",["All activities",*GAMES.values()])
    source=b.selectbox("Input",["All inputs","USB","On-screen"])
    shown=[r for r in entries if activity in ("All activities",titles[r["game_id"]]) and source in ("All inputs",input_name(r["source"]))]
    if not shown:
        note("No matching sessions" if entries else "No sessions yet",
             "Try a different activity or input." if entries else "Finish a game to see your results.")
    for row in shown:
        title=titles[row["game_id"]]
        control={"hall_raw":"Hall","fsr_raw":"FSR"}.get(row.get("channel"))
        if control:
            title+=" · "+control
        if row["game_id"]=="force":
            summary=metrics(json.loads(row["raw"]))[0]+" in target"
        else:
            summary=f'Score {row["score"]}'
        with st.expander(f'**{title}**   ·   {input_name(row["source"])}   ·   {summary}   ·   {row["finished"][:16]}'):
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
        if a.button("Open games", type="primary", use_container_width=True):
            go("Games")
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

