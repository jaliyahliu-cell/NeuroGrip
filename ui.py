import json
from urllib.request import Request,urlopen
import streamlit as st

def api(path, payload=None):
    body = json.dumps(payload).encode() if payload is not None else None
    req = Request("http://127.0.0.1:8008"+path, data=body, headers={"Content-Type":"application/json"})
    with urlopen(req, timeout=2) as res:
        return json.load(res)


from base64 import b64encode
from pathlib import Path
from html import escape


def icon(name):
    paths={
        "logo":"M2 13h4l3-8 5 15 3-10 2 3h3",
        "profile":"M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M4 21v-2a6 6 0 0 1 6-6h4a6 6 0 0 1 6 6v2",
        "usb":"M8 3v5m8-5v5M5 8h14v3a7 7 0 0 1-14 0zM12 18v4",
        "log":"M4 5h16v14H4zM8 9l3 3-3 3m5 0h3",
        "stream":"M2 12h3m3-5v10m4-14v18m4-15v12m4-8v4",
        "health":"M12 2l8 3v7q0 5-8 10-8-5-8-10V5zM8 12l3 3 5-6",
        "history":"M3 12a9 9 0 1 0 2-6L3 8M3 3v5h5m4-1v5l3 2",
        "game":"M7 6h10q4 0 5 11 0 5-6-1H8q-6 6-6 1Q3 6 7 6M6 11h4m-2-2v4m7-2h.2m2-2h.2",
    }
    svg=f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{"white" if name=="logo" else "currentColor"}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="{paths[name]}"/></svg>'
    color="#007770" if name in ("usb","health") else "#145ad1"
    data=b64encode(svg.replace("currentColor",color).encode()).decode()
    return f'<span class="ng-icon ng-{name}"><img alt="" src="data:image/svg+xml;base64,{data}"></span>' 


def panel(kind,title):
    st.html(f'<div class="ng-panel">{icon(kind)}{escape(title)}</div>')


def note(title,message,state="idle"):
    st.html(f'<div class="ng-note {state}"><strong><i></i>{escape(title)}</strong><div>{escape(message)}</div></div>')


def heading(label,title,desc):
    st.html(f'<div class="ng-head"><div class="eyebrow">{escape(label)}</div><h1 class="title">{escape(title)}</h1><div class="desc">{escape(desc)}</div></div>')


def stats(*items):
    st.html('<div class="stats">'+''.join(f'<div><span>{escape(str(k))}</span><b>{escape(str(v))}</b></div>' for k,v in items)+'</div>')


def hero():
    art=b64encode(Path(__file__).with_name("ball.svg").read_bytes()).decode()
    st.html(f"""<section class="ng-hero"><img alt="" src="data:image/svg+xml;base64,{art}">
    <div class="ng-copy"><div class="eyebrow">Hand rehabilitation</div>
    <h1>Grip practice</h1><p>Increase grip, hold steady and release with guided practice.</p></div></section>""")


def mast(label):
    css=Path(__file__).with_name("style.css").read_text(encoding="utf-8-sig")
    dev=label=="Developer console"
    st.html(f"""<style>{css}</style><div class="mast {'dev' if dev else 'patient'}">
    <div class="brand">{icon('logo')}<span>Neuro<b>Grip</b></span></div>
    <span class="tag">{'Developer console' if dev else 'Hand practice'}</span></div>""")
