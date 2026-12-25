import streamlit as st
from cryptography.exceptions import InvalidTag
import patients
from ui import note


def history_section(path, query, entries, metrics):
    s=st.session_state
    pid=s.profile
    section=st.radio("History section",["Sessions","Assessments","Rehab plan","Details","AI Chats","训练跟踪","Export"],
                     horizontal=True,label_visibility="collapsed",key="history_section_"+pid)
    sessions=section=="Sessions"
    patients.init(path)
    if section=="训练跟踪":
        from training_history import render
        try:
            render(path,pid,query)
        except (OSError,InvalidTag):
            st.error("无法读取或保存私密记录。请检查原数据库及配套 live.key。")
        return False
    if section in ("AI Chats","Export"):
        from history_export import history_tools
        history_tools(section,path,query,pid,entries,metrics)
        return False
    rows=query("""SELECT salt,data,revision,datetime(updated,'localtime')
                  FROM patients WHERE patient_id=?""",(pid,))
    if sessions and not rows:
        return True
    if not sessions:
        st.caption("Demo only. Anyone using this Profile ID on this computer can view this record.")
    if rows:
        salt,blob,revision,changed=rows[0]
        try:
            key=patients.local_key(path,salt)
            fields=patients.unlock(key,pid,blob)
        except (FileNotFoundError, InvalidTag):
            st.error("Cannot open this record. Restore the original key or use the previous version for password-protected records.")
            return sessions
    else:
        key,fields,revision,changed=None,{},0,None
    if sessions:
        summary=[]
        if fields.get("Affected hand"):
            summary.append("Affected hand: "+fields["Affected hand"])
        if fields.get("Goal"):
            summary.append("Goal: "+fields["Goal"])
        plans=patients.history(path,pid,key,"rehab_plans",latest=True)
        if plans:
            stamp,plan=plans[0]
            summary.append(f"Latest plan ({stamp[:10]}): "+plan["Exercise"])
        if summary:
            note("Rehab overview","  ·  ".join(summary))
        return True
    if message:=s.pop("patient_saved",""):
        st.success(message)
    def submit(values,table,msg):
        try:
            patients.save(path,pid,key,revision,values,table)
        except ValueError as exc:
            st.error(str(exc))
        else:
            s.patient_saved=msg
            st.rerun()
    if section=="Details":
        if changed:
            st.caption("Last edited · "+changed)
        with st.form("demographics_"+pid+"_"+str(revision)):
            a,b,c=st.columns(3)
            a.text("Profile ID")
            a.text(pid)
            values={"Age":b.number_input("Age",0,120,value=fields.get("Age"),step=1)}
            for col,label,options in [(c,"Gender",["Female","Male","Other","Prefer not to say"]),
                    (a,"Dominant hand",["Left","Right","Both"]),
                    (b,"Affected hand",["Left","Right","Both"]),
                    (c,"Previous surgery",["Yes","No","Unknown"])]:
                values[label]=col.selectbox(label,options,index=options.index(fields[label]) if fields.get(label) else None)
            d,e=st.columns(2)
            for col,label in [(d,"Injury type"),(e,"Rehabilitation stage")]:
                values[label]=col.text_input(label,fields.get(label,""),max_chars=100)
            values["Goal"]=st.text_input("Rehabilitation goal",fields.get("Goal",""),max_chars=240)
            if st.form_submit_button("Save profile",type="primary"):
                submit(values,"patients","Profile saved.")
    else:
        assessment=section=="Assessments"
        table="patient_assessments" if assessment else "rehab_plans"
        records=patients.history(path,pid,key,table) if rows else []
        st.caption("Record existing instructions only. Entries do not change device settings or get sent to AI.")
        with st.expander("New assessment" if assessment else "New plan",expanded=not records):
            with st.form(table+"_"+pid+"_"+str(len(records))):
                a,b=st.columns(2)
                if assessment:
                    values={"Pain (0–10)":a.number_input("Pain (0–10)",0,10,value=None,step=1),
                            "Clearance":b.selectbox("Active grip exercise clearance",["Confirmed","Not cleared","Unknown"],index=None)}
                    labels=["Baseline grip (include unit)","Mobility limitations","Muscle activity (include unit)","Training restrictions"]
                else:
                    values={}
                    labels=["Exercise","Target level (include unit)","Duration","Frequency","Difficulty","Plan notes"]
                for n,label in enumerate(labels):
                    values[label]=[a,b][n%2].text_input(label,max_chars=240).strip()
                if st.form_submit_button("Save assessment" if assessment else "Save plan",type="primary"):
                    if assessment and all(v in (None,"") for v in values.values()):
                        st.error("Enter at least one assessment value.")
                    elif not assessment and not values["Exercise"]:
                        st.error("Enter an exercise.")
                    else:
                        submit(values,table,"Assessment saved." if assessment else "Plan saved.")
        for i,(stamp,row) in enumerate(records):
            with st.expander(("Latest · " if i==0 else "")+stamp,expanded=i==0):
                for name,val in row.items():
                    if val not in (None,""):
                        st.text(f"{name}   ·   {val}")
