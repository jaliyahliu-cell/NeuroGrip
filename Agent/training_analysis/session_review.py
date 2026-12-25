"""Task-level review. Only evidence-supported language can reach the UI."""
import json
from math import isfinite
from collections import Counter

B="balloon_flight"
R="rhythm_training"
TARGETS={B:2,R:4}
TIPS={
 "hold":("长按的起点和结束点更值得关注。","优先练习跟着结束标记松开，长按时留意提示条的尾端。","把长按分成开始、保持、松开三个环节，优先看结束标记。"),
 "beat":("有些节拍没有在目标时间内触发。","先看清节拍到达判定线的时机，再跟随提示操作。","先熟悉节拍间隔，优先对准握紧提示。"),
 "low":("偏离目标时，力度主要落在下界以下。","观察力度条接近下界的时刻，优先保持在目标区内。","关注目标区下边界，记录力度条何时滑出区域。"),
 "high":("偏离目标时，力度主要超过上界。","关注目标区上边界，避免把最高力度当成目标。","以保持在目标范围内为主，留意何时越过上界。"),
 "range":("保持阶段有一部分时间离开了目标区。","跟随目标区提示，留意保持阶段的力度变化。","关注力度条是否持续留在目标范围内。"),
 "repeat":("有效记录中没有突出的未完成项。","下次沿用相同设置，观察表现能否保持。","保留相同条件，优先关注动作的一致性。")
}


def valid(row):
    try:
        c=row["coach"]
        if c["method"] not in ("local","deepseek") or not c.get("signature"):
            return False
        f=c["features"]
        if row["game"]==B:
            vals=[f[k] for k in ("inside","above","below")]
            return all(type(v) in (float,int) and isfinite(v) and 0<=v<=100 for v in vals) and abs(sum(vals)-100)<.1
        return row["game"]==R and all(type(f[k]) is int for k in ("hits","holds")) and 0<=f["holds"]<=min(3,f["hits"])<=3 and f["hits"]<=9
    except (KeyError,TypeError,AttributeError):
        return False


def summarize(rows):
    if Counter(r["game"] for r in rows)!=TARGETS or len({r["id"] for r in rows})!=6:
        raise ValueError("incomplete task")
    good=[r for r in rows if valid(r)]
    facts=["热气球完成 2 局，节奏大师完成 4 局。"]
    if len(good)<6:
        facts.append(f"其中 {6-len(good)} 局数据不足，未计入分析。")
    sources={r["source"] for r in rows}
    hands={r["hand"] for r in rows}
    if len(hands)!=1 or len(sources)!=1 or not hands<={"Left","Right"} or not sources<={"Practice","USB"}:
        return dict(overall="".join(facts),state="混合了不同训练条件，不能合并评价手部表现。",next="按左右手和输入方式分别查看单局记录。")
    if not good:
        return dict(overall="".join(facts),state="没有足够的有效数据评价手部表现。",next="先检查采样和设备连接，再查看单局记录。")
    practice="Practice" in sources
    side="左手" if "Left" in hands else "右手"
    intro="本次为模拟操作，无法评估真实手部功能。" if practice else f"以下仅描述{side}在本次传感器游戏中的表现。"
    features=lambda game:[r["coach"]["features"] for r in good if r["game"]==game]
    b,r=features(B),features(R)
    priorities=[]
    if b:
        facts.append("热气球保持阶段，力度在目标范围内的时间占比"+("依次" if len(b)>1 else "")+"为"+"、".join(f"{f['inside']:.1f}%" for f in b)+"。")
        hi=sum(f["above"] for f in b)
        lo=sum(f["below"] for f in b)
        if hi+lo>=len(b):
            priorities.append("low" if all(f["below"]>f["above"] for f in b) else "high" if all(f["above"]>f["below"] for f in b) else "range")
        if all(f["inside"]>=50 for f in b):
            intro+="热气球每个有效局中，力度留在目标区的时间都超过一半。" if all(f["inside"]>50 for f in b) else "热气球各有效局至少一半时间在目标区内。"
    if r:
        hits=sum(f["hits"] for f in r)
        holds=sum(f["holds"] for f in r)
        facts.append(f"有效节奏训练中，{len(r)*9} 个节拍有 {hits} 次按时握紧，{len(r)*3} 次长按有 {holds} 次按时握紧并松开。")
        if hits<9*len(r):
            priorities.insert(0,"beat")
        if holds<3*len(r):
            priorities.insert(0 if hits>3*holds else len(priorities),"hold")
        rr=[x for x in good if x["game"]==R]
        events=[e for x in rr for e in x.get("events",[]) if isinstance(e,dict) and e.get("duration",0)>0]
        if len(events)==3*len(r):
            started=sum(e.get("onset") is not None for e in events)
            ended=sum(e.get("release") is not None and e.get("onset") is not None for e in events)
            if started>holds and ended==holds:
                intro+=f"有 {started} 次长按按时开始，其中 {started-holds} 次没有在规定时间内记录到松开。"
                priorities=[x for x in priorities if x!="hold"]
                priorities.insert(0,"hold")
        if len(r)>1 and len({x["coach"]["signature"] for x in rr})==1:
            facts.append("各局按时握紧次数依次为"+"、".join(str(f["hits"]) for f in r)+"。")
    if not b or not r:
        intro+="只有一种游戏有可用数据。"
    if "hold" in priorities and len(priorities)>2 and priorities[0]=="hold":
        priorities.append(priorities.pop(1))
    if not priorities:
        priorities=["repeat"]
    return dict(overall="".join(facts),intro=intro,topics=priorities,practice=practice)


def render(report,decision=None,paused=False):
    if not report.get("topics"):
        return report
    topics=report["topics"]
    if decision is None:
        decision=dict(order=topics,wording=[1]*len(topics))
    order,wording=decision["order"],decision["wording"]
    if not isinstance(order,list) or sorted(order)!=sorted(topics) or not isinstance(wording,list) or len(wording)!=len(order) or any(type(i)!=int or i not in (1,2) for i in wording):
        raise ValueError("invalid decision")
    state=report["intro"]+"".join(TIPS[k][0] for k in order[:2])
    if "hold" in order[:2] and not report["practice"]:
        state+="记录无法判断具体原因。"
    if paused:
        advice="当前训练已暂停，请先核对医嘱。"
    else:
        prefix="下次模拟时，" if report["practice"] else "在医嘱允许的原计划内，"
        advice=prefix+TIPS[order[0]][wording[0]]
        if len(order)>1:
            advice+=TIPS[order[1]][wording[1]]
    return dict(overall=report["overall"],state=state,next=advice)


def select(report,model):
    # No free text from the model is displayed and no identifying fields are sent.
    options={k:TIPS[k] for k in report["topics"]}
    msg=json.dumps(dict(summary=report["overall"],mode=report["intro"],options=options),ensure_ascii=False)
    prompt="""你是游戏训练复盘助手。综合所有有效局数、动作达标比例、前后差异和输入方式，按最值得关注的动作排序。
各选项的第0项是已有观察，1和2是两种可选的下次操作建议。优先覆盖两种游戏，选择与表现最匹配的建议，避免归因或诊断。
只输出JSON对象，order为全部选项键按优先级排列的列表，wording为对应的建议序号列表，每项为整数1或2。"""
    answer=model.invoke([("system",prompt),("human",msg)])
    raw=answer.content.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
    decision=json.loads(raw)
    render(report,decision)
    return dict(order=decision["order"],wording=decision["wording"])
