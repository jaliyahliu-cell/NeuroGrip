"""Local coaching with optional, consent-based attachments."""
from html import escape
from io import BytesIO
from PIL import Image, ImageOps
from pypdf import PdfReader
from pypdf.errors import PyPdfError
from http.client import HTTPConnection, HTTPException
import json
from pathlib import Path
from uuid import uuid4

import streamlit as st
from ui import note


def request(port, payload=None, mime=None):
    conn=HTTPConnection("127.0.0.1",port,timeout=60 if payload else 1)
    try:
        if mime:
            conn.request("POST","/files",payload,{"Content-Type":mime})
        elif payload:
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
        if pdf.is_encrypted or not len(pdf.pages):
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
    st.caption("PDF, JPG or PNG · Up to 10 MB. Remove identifying details first.")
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
        st.error("Cannot read this attachment. Use an unlocked PDF or a valid photo up to 10 MB and 25 MP.")
        return upload,None
    if image and mode!="Take photo":
        st.image(image,width=min(320,image.width))
    st.caption(f"{label} · {upload.size/1024:.1f} KB · Not sent")
    return upload,mime


def coach(query,metrics):
    s=st.session_state
    if s.get("coach_owner")!=s.profile:
        s.coach_owner=s.profile
        s.thread=uuid4().hex
        s.dialog=[]
    config=Path(__file__).with_name("agent.port")
    ready=files=False
    try:
        port=int(config.read_text().strip()) if config.exists() else 0
        if 0<port<=65535:
            health=request(port)
            ready=health.get("status")=="ok"
            files=ready and health.get("attachments") is True
    except (HTTPException,OSError,ValueError):
        pass
    status="Connected" if ready else "Offline"
    with st.container(key="coachLayout"):
        info,chat=st.columns([1,2.1])
    with info:
        st.html(f"""<section class="coach-head"><div class="eyebrow">Personalised support</div>
        <h1>AI Assistant</h1><p>Ask about grip practice or discuss your latest session.</p>
        <span class="{'online' if ready else ''}">● &nbsp;{status}</span></section>""")
        if not ready:
            note("AI Assistant unavailable","You can draft a question. Sending is disabled until the local assistant is connected.")
            st.button("Check connection",icon=":material/refresh:")
    with chat,st.container(key="coachbox"):
        if s.dialog:
            with st.container(key="conversation"):
                for question,reply,extra in s.dialog:
                    st.html(f"""<div class="ng-talk mine"><b>You</b><div>{escape(question)}</div>
                        <small>{escape(extra)}</small></div>
                        <div class="ng-talk theirs"><b>AI Assistant</b><div>{escape(reply)}</div></div>""")
            if st.button("New conversation",icon=":material/add:"):
                s.thread=uuid4().hex
                s.dialog=[]
                st.rerun()
        else:
            st.html('<div class="ng-talk theirs"><b>AI Assistant</b><div>What would you like to ask?</div></div>')
        key=s.thread+str(len(s.dialog))
        if not s.dialog:
            for col,label,prompt in zip(st.columns(2),["Understand my score","Discuss my goal"],
                    ["How is the time in target calculated?","My goal for hand practice is "]):
                if col.button(label,use_container_width=True):
                    s[key]=prompt
        with st.container(key="composer"):
            message=st.text_area("Your message",key=key,max_chars=1500,height=80,
                label_visibility="collapsed",placeholder="Message AI Assistant…")
            with st.container(key="chatActions"):
                tools,send=st.columns([2,1],vertical_alignment="center")
                with tools:
                    labels={"Upload PDF or photo":":material/attach_file: Upload PDF or photo",
                            "Take photo":":material/photo_camera: Take photo"}
                    mode=st.segmented_control("Attachment",list(labels),format_func=labels.get,
                        key="mode"+key,label_visibility="collapsed")
        upload,mime=attachment(key,mode)
        if upload and ready and not files:
            st.warning("This assistant only accepts text. Remove the attachment to send a message.")
        extra=""
        rows=query("SELECT finished,samples FROM sessions WHERE profile=? ORDER BY finished DESC LIMIT 1",(s.profile,)) if s.profile else []
        if rows:
            date,raw=rows[0]
            score,avg=metrics(json.loads(raw))
            if st.checkbox("Include my latest practice summary",key="summary"+key):
                extra=f"Force control · {date[:10]} · Time in target {score} · Mean grip during hold {avg}"
                st.caption(extra)
        consent=st.checkbox("Allow the local assistant to process this message, any attachment and selected summary.",
            key="allow"+key+(upload.file_id if upload else "")+extra)
        st.caption("Chat is temporary. Responses do not change your training plan.")
        if send.button("Send message",icon=":material/arrow_upward:",type="primary",key="chatSend",
                     disabled=not (ready and consent and (files and mime if upload else message.strip()))):
            payload=dict(session_id=s.thread,channel="text",language="en-US",patient_text=message.strip(),
                         processing_consent=True)
            if extra:
                payload["practice_summary"]=extra
            try:
                with st.spinner("Waiting for your assistant…"):
                    if upload:
                        file_id=request(port,upload.getvalue(),mime).get("file_id")
                        if not isinstance(file_id,str) or not file_id.strip():
                            raise ValueError
                        payload.update(source="file",file_id=file_id,mime_type=mime)
                    data=request(port,payload)
                reply=data.get("summary_text")
                follow=data.get("follow_up_question") or ""
                if not isinstance(reply,str) or not reply.strip() or not isinstance(follow,str):
                    raise ValueError
            except (OSError,HTTPException,ValueError):
                st.error("No usable reply received. Your draft is still here. The assistant may already have received your message or file.")
            else:
                if upload:
                    extra=("Attached "+mime.split("/")[-1].upper()+" · "+extra).rstrip(" ·")
                s.dialog.append((message.strip(),(reply+"\n\n"+follow).strip(),extra))
                st.rerun()
