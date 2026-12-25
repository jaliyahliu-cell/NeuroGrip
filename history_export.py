"""Profile-scoped local history. Downloads are built in memory only."""
import csv
from datetime import datetime
from io import BytesIO, StringIO
import json
from zipfile import ZipFile, ZIP_DEFLATED

from cryptography.exceptions import InvalidTag
import streamlit as st

import patients
from coach import load_chat


def chats(path,query,pid):
    _,dialog,_=load_chat(path,pid)
    groups=[("Current",dialog)] if dialog else []
    if query("SELECT name FROM sqlite_master WHERE type='table' AND name='assistant_archive'"):
        for n,(salt,blob) in enumerate(query("SELECT salt,data FROM assistant_archive WHERE profile=? ORDER BY rowid DESC",(pid,)),1):
            old=patients.unlock(patients.local_key(path,salt),"chat:"+pid,blob)
            groups.append((f"Archived {n}",old["dialog"]))
    rows=[]
    for label,turns in groups:
        for turn in turns:
            stamp=datetime.fromtimestamp(turn[3]).isoformat(sep=" ",timespec="seconds") if len(turn)==4 else ""
            rows.append(dict(Conversation=label,Date=stamp,Question=turn[0],Reply=turn[1],Summary=turn[2]))
    return rows


def record_rows(path,query,pid,category):
    rows=query("SELECT salt,data,datetime(updated,'localtime') FROM patients WHERE patient_id=?",(pid,))
    if not rows:
        return []
    salt,blob,stamp=rows[0]
    key=patients.local_key(path,salt)
    if category=="Details":
        fields=patients.unlock(key,pid,blob)
        fields.pop("Alias",None)
        return [dict(Date=stamp,**fields)] if fields else []
    table="patient_assessments" if category=="Assessments" else "rehab_plans"
    return [dict(Date=date,**fields) for date,fields in patients.history(path,pid,key,table)]


def session_rows(entries,metrics):
    rows=[]
    for r in entries:
        row=dict(Date=r["finished"],Activity=r["game_id"].replace("_"," ").title(),Input="On-screen" if r["source"]=="Practice" else r["source"],
                 Seconds=r["duration_s"],Score=r.get("score"),Channel=r.get("channel"))
        if r["game_id"]=="force":
            row["Time in target"],row["Mean grip"]=metrics(json.loads(r["raw"]))
        else:
            row["Hold score" if r["game_id"]=="balloon_flight" else "Accuracy (%)"]=r.get("accuracy_pct")
        rows.append(row)
    return rows


def in_range(rows,start,end):
    return [r for r in rows if r["Date"] and start.isoformat()<=r["Date"][:10]<=end.isoformat()]


def csv_value(value):
    if isinstance(value,str) and value.lstrip().startswith(("=","+","-","@")):
        return "'"+value
    return value


def download_bytes(data,fmt):
    if fmt=="JSON":
        return json.dumps(data,ensure_ascii=False,indent=2).encode("utf8")
    out=BytesIO()
    with ZipFile(out,"w",ZIP_DEFLATED) as z:
        for category,rows in data.items():
            buf=StringIO(newline="")
            columns=list(dict.fromkeys(k for row in rows for k in row))
            writer=csv.DictWriter(buf,fieldnames=columns)
            writer.writeheader()
            for row in rows:
                writer.writerow({k:csv_value(v) for k,v in row.items()})
            z.writestr(category.replace(" ","_")+".csv",buf.getvalue().encode("utf-8-sig"))
    return out.getvalue()


def history_tools(section,path,query,pid,entries,metrics):
    try:
        if section=="AI Chats":
            rows=chats(path,query,pid)
            if not rows:
                st.info("No saved chats yet. Send a message in AI Assistant to get started.")
                return
            st.caption("Saved on this computer. Archived chats are separate from your current task.")
            for name in dict.fromkeys(r["Conversation"] for r in rows):
                turns=[r for r in rows if r["Conversation"]==name]
                date=turns[-1]["Date"] or "Date unavailable"
                with st.expander(f"{name} · {date} · {len(turns)} exchanges",expanded=name=="Current"):
                    for row in turns:
                        st.caption(row["Date"] or "Date unavailable")
                        with st.chat_message("user"):
                            st.text(row["Question"])
                            if row["Summary"]:
                                st.text(row["Summary"])
                        with st.chat_message("assistant"):
                            st.text(row["Reply"])
            return

        st.subheader("Export your data")
        choices=["Games","Force control","Assessments","Rehab plan","Details","AI Chats"]
        selected=st.multiselect("Include",choices,placeholder="Choose data to export",key="export_types_"+pid)
        if not selected:
            st.caption("Choose one or more categories. Nothing is selected by default.")
            return
        data={}
        dates=None
        if st.checkbox("Filter by date",key="export_filter_"+pid):
            dates=st.date_input("Date range",value=(),key="export_dates_"+pid)
            st.caption("Local dates, including both days. Details use the last edit date. Undated chats are excluded.")
            if len(dates)!=2:
                st.info("Choose a start and end date.")
                return
        for category in selected:
            if category=="AI Chats":
                rows=chats(path,query,pid)
            elif category in ("Games","Force control"):
                subset=[r for r in entries if (r["game_id"]=="force")==(category=="Force control")]
                rows=session_rows(subset,metrics)
                if category=="Games":
                    details={(i,source):(hand,ft) for i,source,hand,ft in query("""
                        SELECT id,source,json_extract(details,'$.hand'),json_extract(details,'$.ft.score')
                        FROM game_details WHERE profile=?""",(pid,))}
                    for game,row in zip(subset,rows):
                        row["Hand"],row["FT-1"]=details.get((game["session_id"],game["source"]),(None,None))
            else:
                rows=record_rows(path,query,pid,category)
            if dates:
                rows=in_range(rows,*dates)
            if category=="AI Chats" and rows:
                labels=list(dict.fromkeys(r["Conversation"] for r in rows))
                labels={name:name+" · "+(next(r["Date"] for r in reversed(rows) if r["Conversation"]==name) or "Date unavailable") for name in labels}
                chosen=st.multiselect("Conversations",list(labels),format_func=labels.get,key="export_chats_"+pid)
                if not chosen:
                    st.info("Choose the conversations you want to include.")
                    return
                rows=[r for r in rows if r["Conversation"] in chosen]
            if rows:
                data[category]=rows
            else:
                st.caption(category+" · No matching records")
    except (FileNotFoundError,InvalidTag):
        st.error("Cannot read encrypted records. Check the original live.key before continuing.")
        return
    if not data:
        st.info("No records match this selection.")
        return
    st.write("   ·   ".join(f"{name} ({len(rows)})" for name,rows in data.items()))
    fmt=st.radio("File format",["CSV (ZIP)","JSON"],horizontal=True)
    st.caption("Downloads are unencrypted. Keep them private. No original attachments or raw sensor samples are included.")
    ext,mime=("json","application/json") if fmt=="JSON" else ("zip","application/zip")
    st.download_button("Download selected data",download_bytes(data,fmt),
                       file_name="NeuroGrip-"+datetime.now().strftime("%Y%m%d")+"."+ext,
                       mime=mime,icon=":material/download:",type="primary",on_click="ignore")
