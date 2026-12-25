"""Only the active chat assignment can unlock a review."""
import json
import hashlib
import training_store
import subprocess
import os
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path
import streamlit as st
from training_bridge import agent
from training_analysis.brief_review import TARGETS, evidence
from training_analysis.game_plan import next_games,recommendation
from training_analysis.patient_review import tags,prepare,trends,validate


def latest(path,pid,task_id=None):
    if not pid or not task_id or not Path(path).is_file():
        return
    with closing(sqlite3.connect(path)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='game_details'").fetchone():
            return
        # Never infer a task by simply taking the last six games.
        data=db.execute("""SELECT id,game,source,finished,json_extract(details,'$.hand'),
            json_extract(details,'$.visit'),json_extract(details,'$.task_id'),
            json_extract(details,'$.coach'),json_extract(details,'$.ft.events'),json_extract(details,'$.ft.score') FROM game_details WHERE profile=?
            AND json_valid(details) ORDER BY rowid DESC""",(pid,))
        groups={}
        for sid,game,source,date,hand,visit,task,c,events,score in data:
            if not task:
                continue
            key=("task",task)
            groups.setdefault(key,[]).append(dict(id=sid,score=score,game=game,source=source,date=date,hand=hand,
                                                    events=json.loads(events) if events else [],coach=json.loads(c) if c else {}))
        for key,rows in groups.items():
            if key!=("task",task_id):
                continue
            if len(rows)!=6 or Counter(x["game"] for x in rows)!=TARGETS:
                continue
            digest=hashlib.sha256(json.dumps([pid,key,[r['id'] for r in rows]]).encode()).hexdigest()
            report=evidence(rows[::-1])
            if report:
                report["trends"]=trends(rows,list(groups.values())[list(groups).index(key)+1:],evidence)
            return digest,rows[0]["date"],key[0],report


ERRORS={
    "credentials":"DeepSeek 密钥或访问权限有误",
    "balance":"DeepSeek 账户余额不足",
    "initialization":"请检查 Agent 环境和 DeepSeek 密钥配置",
    "connection":"无法连接 DeepSeek",
    "rate_limit":"DeepSeek 请求频率超限，请稍后再试",
    "timeout":"DeepSeek 请求超时",
    "service_error":"DeepSeek 服务暂不可用",
    "invalid_reply":"模型回复为空或未通过内容检查",
    "parameters":"本机模型调用参数不兼容",
    "request_error":"模型请求未完成"
}

class ReviewFailure(Exception):
    pass

def model_decision(report):
    exe=next((agent/p for p in (".venv/Scripts/python.exe","rbcc-agent/Scripts/python.exe") if (agent/p).is_file()),None)
    if not exe and os.environ.get("NEUROGRIP_AGENT_PYTHON"):
        exe=Path(os.environ["NEUROGRIP_AGENT_PYTHON"])
    if not exe or not exe.is_file():
        raise ReviewFailure("请先安装 Agent 运行环境")
    proc=subprocess.run([str(exe),"-B","-X","utf8","-m","training_analysis.review_worker"],
        cwd=agent,input=json.dumps(report),encoding="utf8",capture_output=True,timeout=55,check=True,
        creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    result=json.loads(proc.stdout)
    if isinstance(result,dict) and "error" in result:
        raise ReviewFailure(ERRORS.get(result["error"],"模型请求未完成"))
    return result


def review_card(path,pid,paused=False,dialog=None,task_id=None):
    if paused or not dialog or not task_id:
        return
    found=latest(path,pid,task_id)
    if not found:
        return
    digest,date,kind,report=found
    with st.container(border=True):
        st.caption("当前对话已完成的训练 · "+date)
        if not report:
            st.caption("没有可分析的有效记录，未发送数据。")
            return
        text=dialog[-1][0]
        ctx=tags(text)
        facts,payload=prepare(report,ctx)
        labels="、".join(filter(None,[ctx["side"],*ctx["goals"],*ctx["reported"]]))
        cache="ability14_"+digest+hashlib.sha256(json.dumps(payload).encode()).hexdigest()
        if not st.session_state.get(cache):
            info="本次有效实测特征及可比历史汇总" if payload["valid_rounds"] else "评估限制（不发送模拟成绩或不匹配的指标）"
            if labels:
                st.caption("本次自述"+" · "+labels)
            st.caption("点击即同意将上述可用标签、"+info+"和候选分析与建议发送给 DeepSeek，可能收费。不含身份、原文及原始曲线。")
            if not st.button("生成本次综合反馈",key="ai_review_"+cache,type="primary"):
                return
            try:
                with st.spinner("正在分析握持、发力与松手表现…"):
                    st.session_state[cache]=validate(model_decision(payload),payload)
            except Exception as exc:
                reason=str(exc) if isinstance(exc,ReviewFailure) else "AI 暂时不可用"
                st.warning(reason+"。以下为本机分析，可重试。")
        choice=st.session_state.get(cache)
        st.markdown("**手部能力分析**")
        heading=False
        for i,fact in enumerate(facts):
            if not heading and fact.startswith(("同条件下","缺少其他日期")):
                heading=True
                st.markdown("**与以往相比**")
            st.markdown("**"+fact+"**" if choice and i==choice["focus"] else fact)
        st.markdown("**下一步建议**")
        st.write("生活观察｜"+payload["options"][choice["next"] if choice else 0])
        advice,counts=recommendation(payload,report["excluded"])
        st.write("游戏安排｜"+advice)
        try:
            training_store.review(path,pid,task_id,cache,facts,payload,choice,report["excluded"],advice,counts)
        except (sqlite3.Error,OSError):
            st.warning("反馈未保存，请检查本机数据库和密钥。")
        st.caption("局数为原型演示设置，不是康复处方，不会自动更改任务。实际训练遵循医嘱。")
        note="仅反映训练中的动作表现，不能确诊异常或确认临床恢复。"
        if report["excluded"]:
            note+=f"已排除 {report['excluded']} 局无效记录。"
        st.caption(("本机统计 · DeepSeek 选择分析重点与生活建议 · " if choice else "本机分析 · ")+note)
