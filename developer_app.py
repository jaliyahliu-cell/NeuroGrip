import json
import time
import altair as alt
import streamlit as st
from ui import api, heading, stats, mast, panel, note
from html import escape
from urllib.error import HTTPError

st.set_page_config(page_title="NeuroGrip | Developer",layout="wide")
s=st.session_state
mast("Developer console")
def rows(items):
    st.html("<div>"+"".join(f'<div class="ng-row"><b>{k}</b><span>{v}</span></div>' for k,v in items)+"</div>")

@st.fragment(run_every=1)
def monitor():
    before=time.perf_counter()
    try:
        data=api("/api/developer/status")
        usb=api("/api/usb/status")
    except (OSError,ValueError):
        st.error("API offline · Run Start_Developer.bat to restore the local service. Retrying automatically.")
        return
    delay=(time.perf_counter()-before)*1000
    db=data["database"]
    f=data["latest"]
    age=data["last_age_ms"]
    stream,health=st.columns([1.1,1])
    with stream,st.container(key="streamcard"):
        panel("stream","Sensor stream")
        if usb["error"]:
            st.error(usb["error"])
        if usb["open"]:
            st.caption(f'{usb["port"]} · {usb["baud"]} baud · 8N1')
        if f:
            st.caption(f'ESP32-S3 · {f["t_ms"]} ms · Frame {f["seq"]} · {age} ms ago')
        else:
            note("Waiting for NG1","Check the OTG USB-C port and NG1 firmware." if usb["open"] else "Connect the ESP32-S3 to view raw readings.")
        def reading(key):
            return "—" if not f else "N/A" if f[key] is None else str(f[key])
        stats(("G4 · Hall",reading("hall_raw")),("FSR · NG1 #5",reading("fsr_raw")),("G6 · Bench",reading("emg_raw")))
        st.caption("12-bit ADC · N/A means unavailable. FSR = G5 (A), G7 (B test) or mean A+B per firmware. G6 is diagnostic only.")
        if f:
            trace_data=alt.Chart(alt.Data(values=data["trace"])).transform_fold(
                ["hall","fsr","emg"],as_=["Channel","ADC"]).mark_line().encode(
                x=alt.X("seconds:Q",title="Seconds from now"),
                y=alt.Y("ADC:Q",scale=alt.Scale(domain=[0,4095]),title="Raw ADC counts"),
                color=alt.Color("Channel:N",scale=alt.Scale(domain=["hall","fsr","emg"],range=["#155acc","#ce6400","#066c66"])))
            st.altair_chart(trace_data.properties(height=180),use_container_width=True)
            stats(("Relative grip", "—" if f["grip"] is None else f'{f["grip"]:.1f}%'),
                  ("Received",f'{data["rate_hz"]} Hz' if data["rate_hz"] else "—"))
            with st.expander("Latest NG1 frame"):
                st.json(f)
        stats(("Accepted",data["accepted"]),("Invalid",data["rejected"]),("Gap events",data["gaps"]))
        rows([("Duplicates",data["duplicates"]),("Restarts",data["restarts"]),("Timeouts",data["timeouts"])])
    with health,st.container(key="healthcard"):
        panel("usb","NG1 calibration")
        state=data["calibration"]
        instructions={"offline":"Waiting for a valid NG1 frame.",
                      "rest":"Release the ball. Keep it still and select Set rest.",
                      "held":"Hold the reference position steady and select Set held.",
                      "release":"Release the ball to finish calibration or recover after a gap.",
                      "ready":"Grip input is calibrated. Release before recording."}
        disabled=not f or data["recording"] or bool(data["sockets"])
        channels={"hall_raw":"Hall · G4","fsr_raw":"FSR · NG1 #5"}
        control=st.selectbox("Control channel",list(channels),format_func=channels.get,
                             index=list(channels).index(data["channel"]),disabled=disabled,key="ng_control")
        available=bool(f and f[control] is not None)
        same=control==data["channel"]
        note("Ready" if state=="ready" and same else "Setup",
             instructions["offline"] if not f else "Channel unavailable. Check the sensor and firmware." if not available
             else instructions[state if same else "rest"],"good" if state=="ready" and same else "idle")
        rows([("Active channel",channels[data["channel"]]),("Rest",data["rest"] if data["rest"] is not None else "—"),
              ("Held",data["held"] if data["held"] is not None else "—")])
        if control=="hall_raw" and data.get("hall_filter"):
            st.caption("Hall · 7-frame median · Hold still for 1 second before each click.")
        a,b=st.columns(2)
        step=None
        if a.button("Set rest",disabled=disabled or not available,use_container_width=True):
            step="rest"
        elif b.button("Set held",disabled=disabled or not available or not same or state!="held",use_container_width=True):
            step="held"
        if step:
            try:
                api("/api/ng1/calibration/"+step+"?control="+control,{})
                s.pop("calibration_error",None)
                st.rerun()
            except HTTPError as exc:
                try:
                    detail=json.load(exc).get("detail",str(exc))
                except (ValueError,OSError):
                    detail=str(exc)
                s.calibration_error=(control,f["device_id"],str(detail))
            except OSError:
                s.calibration_error=(control,f["device_id"],"Backend unavailable. Check the connection.")
        error=s.get("calibration_error")
        if error and f and error[:2]==(control,f["device_id"]):
            st.warning(error[2])
        st.caption("Set rest applies the channel selection. Recalibration interrupts active practice.")
        if st.button("Record 30 s bench test",disabled=disabled or not same or state!="ready" or f["grip"]>15,use_container_width=True):
            try:
                api("/api/ng1/test",{})
                st.rerun()
            except OSError:
                st.warning("Check calibration and release the ball before recording.")
        if data["record_count"]:
            st.caption(f'{data["record_count"]} frames · {data["cycles"]} complete grips · {data["test_state"]}')
            if not data["recording"]:
                st.link_button("Download bench CSV","http://127.0.0.1:8010/api/ng1/record.csv",use_container_width=True)
        panel("health","Service health")
        items=[("FastAPI",f"Online · {delay:.0f} ms"),("Uptime",f'{data["uptime_s"]:,} s'),
               ("Game connections",data["sockets"])]
        if db is not None:
            items.extend([("FT-1",f'{data.get("ft_count",0)} scored rounds'),("SQLite",f'{db["practice"]} sessions · {db["games"]} games'),
                          ("Saved results",f'{db["motion"]} motion · {db["ai"]} AI')])
        else:
            items.append(("SQLite","Read failed"))
        rows(items)
    with st.container(key="eventscard"):
        panel("log","Event log")
        st.html("".join(f'<div class="ng-event"><time>{event["time"].split("T")[-1]}</time><span>{escape(event["event"])}</span></div>' for event in data["events"][:8]))


with st.container(key="settingscard"):
    panel("usb","NeuroGrip NG1 · USB serial")
    st.caption("ESP32-S3 · OTG / Hardware CDC · 115200 baud · 8N1 · 50 Hz · NG1,t_ms,seq,hall_raw,fsr_raw,emg_raw")
    try:
        usb=api("/api/usb/status")
        ports=api("/api/usb/ports")
    except OSError:
        st.error("Backend unavailable. Start the developer service.")
        if st.button("Retry"):
            st.rerun()
        st.stop()
    options={r["port"]:r["description"] for r in ports}
    if options:
        left,right=st.columns(2)
        port=left.selectbox("Device",list(options),format_func=options.get,disabled=usb["open"])
        speed=115200
        right.metric("Baud rate",speed)
        info=next(r for r in ports if r["port"]==port)
        st.caption(f'{port} · VID {info["vid"]:04X} · PID {info["pid"]:04X} · 8N1')
    else:
        note("No serial ports detected","Connect the ball with a USB data cable, then scan again.")
    a,b,c=st.columns(3)
    if a.button("Scan ports",icon=":material/refresh:",type="secondary" if options else "primary",use_container_width=True):
        st.rerun()
    try:
        if b.button("Connect",disabled=usb["open"] or not options,type="primary",use_container_width=True):
            api("/api/usb/connect",{"port":port,"baud":speed})
            st.rerun()
        if c.button("Disconnect",disabled=not usb["open"],use_container_width=True):
            api("/api/usb/disconnect",{})
            st.rerun()
    except OSError:
        st.error("Could not change the connection. Rescan the port and check other serial applications.")
monitor()
a,b=st.columns(2)
a.link_button("API documentation","http://127.0.0.1:8010/docs",use_container_width=True)
if b.button("Capture buffer", use_container_width=True):
    try:
        s.capture=api("/api/developer/frames")
    except OSError:
        s.capture=[]
        st.error("Input service unavailable.")
if "capture" in s:
    if s.capture:
        st.download_button(f'Download snapshot · {len(s.capture)} frames',json.dumps(s.capture),"frames.json","application/json")
    else:
        st.info("Buffer empty. Nothing was exported.")
