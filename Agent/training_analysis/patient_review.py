import json,re
from datetime import date
from .session_review import B,R

GOALS=(
    ("独立喝水",r"喝水|水杯|饮水|drink water|hold a cup"),
    ("使用筷子",r"筷子|chopsticks"),
    ("放下毛巾",r"毛巾|towel"),
    ("扣纽扣",r"纽扣|扣子|button a shirt"),
    ("书写",r"写字|握笔|handwriting"),
    ("使用工具",r"握工具|使用工具|握住工具"),
    ("拿放物品",r"拿东西|放下物品|拿放|拿起物品")
)


def tags(text,goal="",affected=""):
    """Allowlisted labels only. Do not copy messages, names or diagnoses."""
    sides={s for s in ("左手","右手") if s in text}
    side={"Left":"左手","Right":"右手","Both":"双手"}.get(affected,"")
    if not side and len(sides)==1:
        side=next(iter(sides))
    goals=[g for g,pattern in GOALS if re.search(pattern,goal or text,re.I)]
    # Use positive self-reports only, never turn exercise instructions into symptoms.
    complaints=[]
    for clause in re.split(r"[，。！？；,\n]",text):
        if re.search(r"无明显|未出现|并没有|没有|未见|并无|不再|否认|未曾|医嘱|医生建议|训练|练习|不会|已经不|并非",clause):
            continue
        if re.search(r"抓握能力.{0,4}下降|握力下降|握力减弱",clause):
            complaints.append("抓握能力下降")
        if re.search(r"不自主地?松手|突然松手|容易滑落|手中滑落|容易掉",clause):
            complaints.append("拿物时意外松手")
        if re.search(r"力度不稳|握不稳|拿不稳|抓握不稳|握持不稳",clause):
            complaints.append("握持力度不稳")
        if re.search(r"松开.{0,6}缓慢|松手困难|难以松手",clause):
            complaints.append("主动松开较慢或困难")
    return dict(side=side,goals=goals[:2],reported=list(dict.fromkeys(complaints))[:3])



def measures(rounds):
    values={}
    b=[r for r in rounds if r['game']==B]
    r=[r for r in rounds if r['game']==R]
    if b:
        values['保持力度达标时间占比']=sum(x['inside'] for x in b)/len(b)
    if r:
        values['按时握紧率']=100*sum(x['hits'] for x in r)/(9*len(r))
        values['按时握紧并松开率']=100*sum(x['completed_holds'] for x in r)/(3*len(r))
    return values

def trends(rows,older,evidence):
    # Compare complete sets per skill, with one observation per distinct day.
    def day(group):
        try:
            days={date.fromisoformat(x["date"][:10]) for x in group}
            if len(days)==1:return days.pop()
        except (TypeError,ValueError,KeyError):pass
    def signature(group,g):
        return sorted(str(x["coach"].get("signature")) for x in group if x["game"]==g)
    today=day(rows)
    result={}
    if not today or any(x['source']!='USB' for x in rows) or len({x['hand'] for x in rows})!=1:return result
    for g,n in [(B,2),(R,4)]:
        if any(not isinstance(x.get("coach"),dict) for x in rows):continue
        sig=signature(rows,g)
        if len(set(sig))!=1:continue
        points=[]
        for group in [rows,*older]:
            d=day(group)
            if not d or d>today or (points and d>=points[-1][0]):continue
            if any(x["source"]!="USB" or x["hand"]!=rows[0]["hand"] or not isinstance(x.get("coach"),dict) for x in group):continue
            rep=evidence(group)
            if not rep:continue
            valid=[x for x in rep["valid_rounds"] if x["game"]==g]
            if len(valid)==n and signature(group,g)==sig:
                points.append((d,measures(valid)))
            elif group is rows:break
            if len(points)==3:break
        if len(points)>=2 and points[0][0]==today:
            for k in points[0][1]:
                result[k]=[round(v[k],1) for _,v in reversed(points)]
    return result

def change(seq):
    if len(seq)==2:
        return "较上次"+("提高" if seq[1]>seq[0] else "降低" if seq[1]<seq[0] else "持平")
    a,b,c=seq
    return "逐次提高" if a<b<c else "逐次降低" if a>b>c else "持平" if a==b==c else "有波动"

def prepare(report,ctx):
    rounds=report["valid_rounds"]
    hand={"Left":"左手","Right":"右手"}[rounds[0]["hand"]]
    side=ctx["side"]
    facts=[]
    issues=ctx["reported"]
    if issues:
        facts.append("你提到"+side+"有以下困难："+"、".join(issues)+"。")
        if any("意外松手" in x or "不稳" in x for x in issues):
            facts.append("从你的描述看，难点在于持续握稳物品，不能据此判断主动松手是否困难。")
        elif "主动松开较慢或困难" in issues:
            facts.append("你描述的困难集中在放下物品时主动结束抓握的环节。")
    limitation=""
    if report["mixed"]:limitation="本次混用了不同手侧或输入方式"
    elif report["simulation"]:limitation=f"本次是{hand}模式的模拟操作"
    elif side and side!=hand:limitation=f"本次测的是{hand}"
    metrics={}
    history={}
    if limitation:
        facts.append(limitation+"，无法判断"+(side or "手部")+"实际能力是否异常或正在恢复。")
    else:
        metrics=measures(rounds)
        history=report.get("trends",{})
        b=[x for x in rounds if x["game"]==B]
        r=[x for x in rounds if x["game"]==R]
        if b:
            v=metrics['保持力度达标时间占比']
            direction=sum(x['below']-x['above'] for x in b)
            facts.append(f"{hand}持续握持时，平均有{v:.0f}%的时间力度在设定范围内"+("，偏离时以力度偏低为主" if direction>0 else "，偏离时以力度偏高为主" if direction<0 else "")+"。")
        if r:
            starts=sum(x['hits'] for x in r)
            facts.append(f"{hand}在{9*len(r)}次抓握中有{starts}次按时发力。")
            good=sum(x['completed_holds'] for x in r)
            if all(x['completed_holds']<=x.get('hold_starts',-1)<=3 for x in r):
                count=sum(x['hold_starts'] for x in r)
                if count:
                    facts.append(f"{count}次按时开始的持续抓握中，{good}次也按时松开。"+("从握住到松开的衔接值得关注。" if good<count else "这些动作的握放衔接都符合要求。"))
                else:facts.append("持续抓握均未按时开始，无法单独评价松手。")
            else:facts.append(f"{3*len(r)}次持续抓握中，{good}次按时完成握紧和松开。")
        if history:
            names={"保持力度达标时间占比":"持续握持时力度在范围内的时间占比","按时握紧率":"按时发力的比例","按时握紧并松开率":"按时完成握放的比例"}
            for k,v in history.items():
                facts.append("同条件下，"+names[k]+change(v)+"（"+" → ".join(f"{x:g}%" for x in v)+"）。")
            up=[k for k,v in history.items() if change(v)=="逐次提高"]
            down=[k for k,v in history.items() if change(v)=="逐次降低"]
            if up and down:
                facts.append("不同动作的变化方向不一致，不能用某一项的进步代表整只手的恢复。")
            elif up:
                facts.append("最近三个可比训练日的记录显示，"+"、".join(names[k] for k in up)+"有改善迹象，能否在生活中做到还需核实。")
            elif down:
                facts.append("有指标连续两次下降，建议把这些记录带给康复师核对。")
        else:facts.append("缺少其他日期的同条件实测，暂时无法判断变化趋势。")
    options=["记录最近一次拿放物品时，在哪一步需要帮助，复诊时与康复师讨论。"]
    if "独立喝水" in ctx["goals"]:
        options+=["回顾上次喝水时，杯子是刚拿起就滑动，还是端了一会儿才滑动，记录下来供复诊讨论。",
                  "记录上次喝水时能否把杯子放稳后再松手，复诊时与康复师讨论。"]
    if "使用筷子" in ctx["goals"]:options.append("用筷子还涉及手指配合，建议另行记录夹取和放下食物时需要的帮助。")
    if "放下毛巾" in ctx["goals"]:options.append("回顾上次放毛巾时，记录是抓不牢，还是到了篮子上方难以松开。")
    return facts,dict(context=ctx,valid_rounds=[] if limitation else rounds,
            observations=facts,history=history,options=options)

PROMPT="""你是手部训练复盘助手。综合自述、实测和跨日趋势，根据history各项变化和valid_rounds判断最值得关注的功能变化或短板，从observations选一句作为核心结论，再从options选出最匹配的生活建议。仅返回JSON对象，格式为 {"focus":0,"next":0}，两项均为从0开始的整数下标。若无实测则突出自述所涉及的功能环节。优先匹配具体目标和薄弱环节。意外滑落与主动松开不同。没有实测时仅按自述选择。不得根据模拟数据推断手部能力。"""

def generate(payload,model):
    answer=model.invoke([("system",PROMPT),("human",json.dumps(payload,ensure_ascii=False,allow_nan=False))])
    raw=answer.content
    if isinstance(raw,list):
        raw="".join(x if isinstance(x,str) else x.get("text","") for x in raw if isinstance(x,(str,dict)))
    choice=json.loads(raw.strip().removeprefix("```json").removesuffix("```"))
    return validate(choice,payload)

def validate(choice,payload):
    for key,field in (("focus","observations"),("next","options")):
        if not isinstance(choice,dict) or type(choice.get(key))!=int or not 0<=choice[key]<len(payload[field]):
            raise ValueError
    return {k:choice[k] for k in ("focus","next")}
