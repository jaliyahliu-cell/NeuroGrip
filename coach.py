"""Local coaching with optional, consent-based attachments."""
from html import escape
from io import BytesIO
from PIL import Image, ImageOps
from pypdf import PdfReader
from pypdf.errors import PyPdfError
from http.client import HTTPConnection, HTTPException
import json
import os
import time
from base64 import b64encode
from hashlib import sha256
import sqlite3
from contextlib import closing
from cryptography.exceptions import InvalidTag
from patients import local_key, seal, unlock
from pathlib import Path
from uuid import uuid4

import streamlit as st
import round_goals
import training_store
import voice_input
from ui import note


def request(port, payload=None):
    conn=HTTPConnection("127.0.0.1",port,timeout=60 if payload else 1)
    try:
        if payload:
            conn.request("POST","/chat",json.dumps(payload),{"Content-Type":"application/json"})
        else:
            conn.request("GET","/health")
        response=conn.getresponse()
        if response.status!=200:
            raise ValueError
        data=json.loads(response.read(65536))
        if not isinstance(data,dict):
            raise ValueError
        return data
    finally:
        conn.close()


LIMIT=10*1024*1024


def preview(upload):
    if not 0<upload.size<=LIMIT:
        raise ValueError("Choose a non-empty file up to 10 MB.")
    raw=upload.getvalue()
    ext=Path(upload.name).suffix.lower()
    if ext==".pdf":
        if not raw.startswith(b"%PDF-"):
            raise ValueError("Invalid PDF.")
        pdf=PdfReader(BytesIO(raw))
        if pdf.is_encrypted or not 1<=len(pdf.pages)<=5:
            raise ValueError("Choose an unlocked PDF with at least one page.")
        return "application/pdf",f"PDF · {len(pdf.pages)} page(s)",None
    with Image.open(BytesIO(raw),formats=["JPEG","PNG"]) as photo:
        if photo.format!={".png":"PNG",".jpg":"JPEG",".jpeg":"JPEG"}.get(ext):
            raise ValueError("File type mismatch.")
        if photo.width*photo.height>25000000:
            raise ValueError("Choose a smaller photo.")
        label=f"{photo.format} · {photo.width} × {photo.height}"
        mime=Image.MIME[photo.format]
        photo.thumbnail((600,480))
        return mime,label,ImageOps.exif_transpose(photo)


def attachment(key,mode):
    if not mode:
        return None,None
    st.caption("PDF (1–5 pages), JPG or PNG · Up to 10 MB. Remove identifying details first.")
    if mode=="Take photo":
        st.caption("Allow camera access to take a photo, or switch to upload.")
        upload=st.camera_input("Take a photo",key="camera"+key)
    else:
        upload=st.file_uploader("Choose a file",type=["pdf","jpg","jpeg","png"],
            key="file"+key,label_visibility="collapsed")
    if not upload:
        return None,None
    try:
        mime,label,image=preview(upload)
    except (ValueError,OSError,PyPdfError,Image.DecompressionBombError,KeyError,OverflowError):
        st.error("Cannot read this attachment. Use an unlocked 1–5 page PDF or a valid photo up to 10 MB and 25 MP.")
        return upload,None
    if image and mode!="Take photo":
        st.image(image,width=min(320,image.width))
    st.caption(f"{label} · {upload.size/1024:.1f} KB · Not sent")
    return upload,mime


def init_chat(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS assistant_memory (
            profile TEXT PRIMARY KEY, salt BLOB NOT NULL, data BLOB NOT NULL,
            version TEXT NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS assistant_archive (
            profile TEXT NOT NULL, salt BLOB NOT NULL, data BLOB NOT NULL)""")


def load_chat(path,pid,*,include_task=False):
    init_chat(path)
    with closing(sqlite3.connect(path)) as db:
        row=db.execute("SELECT salt,data,version FROM assistant_memory WHERE profile=?",(pid,)).fetchone()
    if not row:
        return (uuid4().hex,[],None) + ((None,) if include_task else ())
    salt,blob,version=row
    chat=unlock(local_key(path,salt),"chat:"+pid,blob)
    return (chat["thread"],chat["dialog"],version) + ((chat.get("task"),) if include_task else ())


def save_chat(path,pid,thread,dialog,version,task=None,*,archive=False):
    salt=os.urandom(16)
    if task and task.get("task_id"):
        training_store.init(path)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        current=db.execute("SELECT version FROM assistant_memory WHERE profile=?",(pid,)).fetchone()
        if (current[0] if current else None)!=version:
            return False
        if archive:
            db.execute("""INSERT INTO assistant_archive(profile,salt,data)
                          SELECT profile,salt,data FROM assistant_memory WHERE profile=?""",(pid,))
        blob=seal(local_key(path,salt,create=version is None),"chat:"+pid,
                  {"thread":thread,"dialog":dialog,"task":task})
        db.execute("INSERT OR REPLACE INTO assistant_memory(profile,salt,data,version) VALUES(?,?,?,?)",
                   (pid,salt,blob,uuid4().hex))
        if task and task.get("task_id"):
            training_store.issue(db,pid,task)
    return True


def recent_turns(dialog):
    now=time.time()
    recent=[]
    for turn in reversed(dialog):
        if len(turn)==4 and 0 <= now-turn[3] < 7*86400:
            recent.append({"user":turn[0][:1500],"assistant":turn[1][:1500]})
            if len(recent)==20:
                break
    return recent[::-1]


def coach(query,metrics,ft_summary,path):
    s=st.session_state
    pid=s.profile
    if s.get("coach_owner")!=pid:
        s.coach_owner=pid
        s.thread=uuid4().hex
        s.dialog=[]
    version=None
    task=None
    if pid:
        try:
            thread,dialog,version,task=load_chat(path,pid,include_task=True)
        except (InvalidTag,OSError,sqlite3.Error):
            st.error("Cannot read chat memory. Check the local database and its original live.key file.")
            return
        if version:
            s.thread,s.dialog=thread,dialog

    if s.get("task_thread") != s.thread:
        s.pop("round_goals",None)
        s.pop("demo_paused",None)
        s.task_thread=s.thread
    if pid and version:
        if task is None and s.dialog:
            # Only legacy chats lack structured metadata. Match the exact demo line.
            lines=s.dialog[-1][1].splitlines()
            zh="演示任务（非医疗处方）：热气球 2 局，节奏大师 4 局。" in lines
            if zh or "Demo only, not a prescription. Balloon Flight × 2 · Rhythm Training × 4." in lines:
                task=dict(demo_targets=dict(balloon_flight=2,rhythm_training=4),zh=zh)
        if task is not None:
            s.goal_zh=task.get("zh",False)
            round_goals.accept_reply(s,task)
            active=round_goals.current(s)
            if active and task.get("task_id") and query:
                training_store.restore(path,pid,task)
                saved=query("""SELECT game,id FROM game_details
                    WHERE profile=? AND json_extract(details,'$.task_id')=? ORDER BY rowid""",(pid,task["task_id"]))
                for game,rid in saved:
                    round_goals.completed(s,game,rid)

    def remember(thread,dialog,data=None,*,archive=False):
        data=data or {}
        meta=dict(demo_targets=data.get("demo_targets"),game_order=data.get("game_order"),paused=bool(data.get("paused")),
                  zh=s.get("coach_language")=="中文")
        if meta["demo_targets"]:
            current=round_goals.current(s)
            ongoing=current and any(len(current["finished"][g])<n for g,n in current["targets"].items())
            meta["task_id"]=current["task_id"] if ongoing and current.get("task_id") else uuid4().hex
        if meta["paused"]:
            round_goals.accept_reply(s,meta)
        if pid:
            try:
                if not save_chat(path,pid,thread,dialog,version,task=meta,archive=archive):
                    st.warning("This conversation changed in another tab. Reload before continuing.")
                    return
            except (OSError,sqlite3.Error):
                st.error("Could not save this conversation. Check local storage.")
                return
        s.thread,s.dialog=thread,dialog
        s.pop("mic_review",None)
        s.pop("attachment_token",None)
        s.pop("attachment_draft",None)
        st.rerun()

    config=Path(__file__).with_name("agent.port")
    ready=False
    try:
        port=int(config.read_text().strip()) if config.exists() else 0
        if 0<port<=65535:
            health=request(port)
            ready=health.get("status")=="ok"
    except (HTTPException,OSError,ValueError):
        pass
    status="Connected · Local Agent" if ready else "Offline"
    with st.container(key="coachLayout"):
        info,chat=st.columns([1,2.1])
    with info:
        avatar=b64encode(Path(__file__).with_name("assistant.svg").read_bytes()).decode()
        st.html(f"""<section class="coach-head"><div class="eyebrow">Personalised support</div>
        <h1><img alt="" src="data:image/svg+xml;base64,{avatar}">AI Assistant</h1><p>Ask about grip practice or discuss your latest session.</p>
        <span class="{'online' if ready else ''}">● &nbsp;{status}</span></section>""")
        if pid:
            st.caption("7-day memory · Current chat only. Full history saved locally. Anyone using this Profile ID can read this chat.")
        else:
            st.caption("Temporary chat · Sign in before chatting to remember this conversation.")
        if pid and round_goals.current(s):
            round_goals.render_progress(s,compact=True)
            if st.button("查看游戏任务" if s.goal_zh else "Open games",key="open_demo_games",use_container_width=True):
                s.page="Games"
                st.rerun()
            st.caption("演示次数仅供体验，综合反馈在完成任务后显示。")
        if not ready:
            note("AI Assistant unavailable","You can draft a question. Sending is disabled until the local assistant is connected.")
            st.button("Check connection",icon=":material/refresh:")
    with chat,st.container(key="coachbox"):
        if pid and path:
            from session_feedback import review_card
            review_card(path,pid,s.get("demo_paused",False),s.dialog,(task or {}).get("task_id"))
        if s.dialog:
            with st.container(key="conversation"):
                for question,reply,extra,*_ in s.dialog:
                    st.html(f"""<div class="ng-talk mine"><b>You</b><div>{escape(question)}</div>
                        <small>{escape(extra)}</small></div>
                        <div class="ng-talk theirs"><b>AI Assistant</b><div>{escape(reply)}</div></div>""")
            with st.popover("New conversation",icon=":material/add:"):
                if pid and st.button("Save to History and start new",key="archive"+s.thread,type="primary"):
                    remember(uuid4().hex,[],archive=True)
                st.write("Clearing without saving removes this chat on this computer. It does not delete records held by the model service.")
                if st.button("Clear chat and start over",key="reset"+s.thread):
                    remember(uuid4().hex,[])
        else:
            st.html('<div class="ng-talk theirs"><b>AI Assistant</b><div>What would you like to ask?</div></div>')
        key=s.thread+str(len(s.dialog))
        if not s.dialog:
            for col,label,prompt in zip(st.columns(2),["Understand my score","Discuss my goal"],
                    ["How is the time in target calculated?","My goal for hand practice is "]):
                if col.button(label,use_container_width=True):
                    s[key]=prompt
        voice_token=voice_input.dictation(key)
        with st.container(key="composer"):
            message=st.text_area("Your message",key=key,max_chars=1500,height=80,
                label_visibility="collapsed",placeholder="Message AI Assistant…")
            with st.container(key="chatActions"):
                tools,send=st.columns([2,1],vertical_alignment="center")
                labels={"Upload PDF or photo":":material/attach_file: Upload PDF or photo",
                        "Take photo":":material/photo_camera: Take photo"}
                mode=tools.segmented_control("Attachment",list(labels),format_func=labels.get,
                    key="mode"+key,label_visibility="collapsed")
        upload,mime=attachment(key,mode)
        attachment_text=""
        if upload and mime:
            from local_text import extract_text
            token=key+sha256(upload.getvalue()).hexdigest()
            if s.get("attachment_token")!=token:
                if st.button("Extract text locally",key="read"+token):
                    try:
                        with st.spinner("Reading on this computer…"):
                            s.attachment_draft=extract_text(upload.getvalue(),mime)
                        s.attachment_token=token
                    except Exception:
                        st.error("Cannot extract text. Try a clearer photo or paste the text instead.")
            if s.get("attachment_token")==token:
                st.caption("核对并删除身份信息。仅发送下框文字，不发送原文件。提取文字会作为对话内容保存在本机。")
                attachment_text=st.text_area("Review extracted text",value=s.attachment_draft,key="edit"+token).strip()
        text="\n".join(filter(None,[message.strip(),attachment_text]))
        if len(text)>1500:
            st.warning("Shorten your message and attachment text to 1,500 characters in total.")
        extra=""
        rows=query("SELECT finished,samples FROM sessions WHERE profile=? ORDER BY finished DESC LIMIT 1",(s.profile,)) if s.profile else []
        if rows:
            date,raw=rows[0]
            score,avg=metrics(json.loads(raw))
            if st.checkbox("Include my latest practice summary",key="summary"+key):
                extra=f"Force control · {date[:10]} · Time in target {score} · Mean grip during hold {avg}"
                st.caption(extra)
        if ft_summary and st.checkbox("Include my latest FT-1 score",key="ft"+key):
            extra=" · ".join(filter(None,[extra,ft_summary]))
            st.caption(ft_summary)
        language=st.selectbox("Reply language / 回复语言", ["中文","English"],key="coach_language")
        st.caption("仅使用虚构资料。Agent 闲置 15 分钟后重置。发送时附当前对话近 7 天内最近 20 轮有时间记录的内容，不含归档。")
        review="我已核对转写文字。" if s.get("mic_review") and not s.mic_review["error"] else ""
        consent=st.checkbox(review+"同意本机处理，并将本条文字、核对后的附件文字、上述对话上下文及勾选的训练摘要发送给 DeepSeek，可能产生费用。"
                            " I agree to share the reviewed text, recent chat and selected training summary with DeepSeek. API charges may apply.",
                            key="deepseek_consent_"+key+extra+"_"+voice_token+sha256(text.encode()).hexdigest())
        st.caption("Responses do not change your training plan.")
        if send.button("Send message",icon=":material/arrow_upward:",type="primary",key="chatSend",
                     disabled=not (ready and consent and 0<len(text)<=1500 and (not upload or attachment_text))) and ready and consent:
            payload=dict(session_id=s.thread,channel="text",language="zh-CN" if language=="中文" else "en-US",patient_text=text,history=recent_turns(s.dialog),
                         processing_consent=True,external_consent=consent)
            if extra:
                payload["practice_summary"]=extra
            try:
                with st.spinner("Waiting for your assistant…"):
                    data=request(port,payload)
                reply=data.get("summary_text")
                follow=data.get("follow_up_question") or ""
                if not isinstance(reply,str) or not reply.strip() or not isinstance(follow,str):
                    raise ValueError
            except (OSError,HTTPException,ValueError):
                st.error("No usable reply received. Your draft is still here. The assistant may already have received your message text.")
            else:
                if upload:
                    extra=("Attached "+mime.split("/")[-1].upper()+" · "+extra).rstrip(" ·")
                turn=(text,(reply+"\n\n"+follow).strip(),extra,time.time())
                remember(s.thread,s.dialog+[turn],data)
