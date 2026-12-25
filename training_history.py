import json
import streamlit as st
import training_store as store
from patients import local_key,unlock


def render(path,pid,query):
    store.update(path,pid)
    tasks=query("""SELECT task_id,targets,completed,hand,status,datetime(created_at,'localtime')
        FROM training_tasks WHERE profile=? ORDER BY rowid DESC""",(pid,))
    names=dict(balloon_flight="热气球",rhythm_training="节奏大师")
    labels={None:"不关联任务"}
    st.markdown("#### 已下发任务")
    if not tasks:st.caption("尚无正式下发的任务。")
    for tid,targets,completed,hand,status,when in tasks:
        done=json.loads(completed)
        counts=" · ".join(f"{names[g]} {done.get(g,0)}/{n}" for g,n in json.loads(targets).items())
        labels[tid]=f"{when} · {tid[:8]}"
        flag={"issued":"已下发","in_progress":"进行中","completed":"已完成"}[status]
        st.write(f"{labels[tid]} · {hand or '未选手侧'} · {counts} · {flag}")

    st.markdown("#### 主观状态")
    st.caption("仅保存在本机，不自动发送给 AI。0 表示没有，10 表示最强。")
    with st.form("self_"+pid,clear_on_submit=True):
        tid=st.selectbox("关联任务",list(labels),format_func=labels.get)
        pain=st.slider("疼痛",0,10)
        fatigue=st.slider("疲劳",0,10)
        discomfort=st.text_input("新增或加重的不适",max_chars=300)
        activity=st.text_input("日常活动完成情况",max_chars=300)
        change=st.text_area("和上次相比有什么变化？",max_chars=500)
        if st.form_submit_button("保存自述"):
            store.self_report(path,pid,tid,dict(pain=pain,fatigue=fatigue,discomfort=discomfort,activity=activity,change=change))
            st.success("自述已保存。")
    for rid,tid,salt,data,t in query("""SELECT id,task_id,salt,data,datetime(recorded_at,'localtime')
        FROM patient_self_reports WHERE profile=? ORDER BY rowid DESC""",(pid,)):
        with st.expander(f"{t} · 自述 · {tid[:8] if tid else '未关联'}"):
            r=unlock(local_key(path,salt),"self:"+pid+":"+rid,data)
            st.text(f"疼痛 {r['pain']}/10　疲劳 {r['fatigue']}/10")
            for k,n in [('discomfort','不适'),('activity','日常活动'),('change','变化')]:
                if r[k]:st.text(n+" · "+r[k])

    st.markdown("#### 综合反馈和后续建议")
    st.caption("建议仅供回看，不会自动修改任务。")
    rows=query("""SELECT f.task_id,f.review_id,f.method,f.salt,f.analysis,f.daily_advice,g.reason,
        datetime(f.created_at,'localtime') FROM training_feedback f JOIN game_advice g
        USING(profile,task_id,review_id) WHERE f.profile=? ORDER BY f.rowid DESC""",(pid,))
    if not rows:st.caption("完成任务后在 AI Assistant 生成综合反馈。")
    for tid,rid,method,salt,blob,daily,advice,t in rows:
        with st.expander(f"{t} · {tid[:8]} · {method}"):
            key=local_key(path,salt)
            owner=json.dumps([pid,tid,rid])
            info=unlock(key,owner,blob)
            for i,line in enumerate(info["facts"]):
                st.text(("重点 · " if i==info["focus"] else "")+line)
            st.text("生活观察 · "+unlock(key,"daily:"+owner,daily))
            st.text("本机游戏建议 · "+advice)

    st.markdown("#### USB 长期监测")
    st.caption("同手、同校准和同游戏设置分开比较。个人样本按既往有效配对日统计。研究演示，不作诊断。")
    days=query("""SELECT b.day,b.hand,b.sample_count,b.reference_values,a.indicators,a.warning_status
        FROM patient_baselines b LEFT JOIN anomaly_records a ON a.baseline_id=b.id
        WHERE b.profile=? ORDER BY b.day DESC,b.id DESC""",(pid,))
    if not days:st.caption("同一天两款游戏各需至少一次有效 USB 实测。")
    for day,hand,n,ref,indicators,status in days:
        channels="、".join({"force":"握力","timing":"时序"}[x] for x in json.loads(indicators or "[]"))
        flag={None:"未触发","pending":"单日超限，待确认","confirmed":"连续两日超限"}[status]
        x,y=json.loads(ref)
        st.text(f"{day} · {hand} · 既往 {n} 日 · 模型参考 {x:.2f} / {y:.2f} · {channels}{flag}")

