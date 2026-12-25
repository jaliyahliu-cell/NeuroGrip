"""Deterministic FT-1 interpretation. No clinical thresholds or training changes."""
import math
import json
from statistics import median

BALLOON = "balloon_flight"
RHYTHM = "rhythm_training"
INVALID = "本局有效数据不足，无法判断动作表现，也不计入历史对比。"


def number(x, high=100):
    if type(x) not in (float, int) or not math.isfinite(x) or not 0 <= x <= high:
        raise ValueError
    return x


def describe(game, ft):
    if ft.get("version") != "FT-1" or ft.get("error") or ft["game_id"] != game:
        raise ValueError
    ms=ft["metrics"]
    if len(ms)!=(3 if game==BALLOON else 5):
        raise ValueError
    scores=[number(m["score"]) for m in ms]
    if abs(number(ft["score"])-sum(scores)/len(scores))>.51:
        raise ValueError
    if game==BALLOON:
        cv=number(ms[0]["value"],100000)
        error=number(ms[1]["value"])
        inside=100-number(ms[2]["value"])
        high=number(ft["above_pct"])
        low=number(ft["below_pct"])
        if abs(inside+high+low-100)>.05:
            raise ValueError
        choices=[f"保持阶段约有{round(inside)}%的时间力度在目标范围内"]
        if high+low>=1:
            choices[0]+= ("，偏离时主要是用力偏大" if high>low else
                          "，偏离时主要是用力偏小" if low>high else "，偏离时有高有低")
        first,last=[number(v,1) for v in ft["half_means"]]
        delta=round((last-first)*100)
        change=("高" if delta>0 else "低")+str(abs(delta))+"个百分点" if delta else "基本相同"
        choices.append(f"保持阶段后半段的平均相对力度与前半段基本相同" if not delta else
                       f"保持阶段后半段的平均相对力度比前半段{change}")
        # Prefer the directly observable time-in-range when no clear direction dominates.
        if scores[0]==min(scores) and abs(delta)>=5:
            choices.reverse()
        return choices,inside,dict(cv=cv,rmse=error,inside=inside,above=high,below=low,change_pp=delta)
    if game!=RHYTHM:
        raise ValueError
    events=ft["events"]
    holds=[e for e in events if e["duration"]>0]
    if len(events)!=9 or len(holds)!=3:
        raise ValueError
    timing=[number(e["onset"],120000)-number(e["at"],120000) for e in events if e["onset"] is not None]
    releases=[number(e["release"],120000)-number(e["at"],120000)-number(e["duration"],120000)
              for e in holds if e["release"] is not None and e["onset"] is not None]
    hits,done=len(timing),len(releases)
    if any(abs(t)>360.01 for t in timing+releases):
        raise ValueError
    if abs(number(ms[3]["value"])-100*(9-hits)/9)>.01 or abs(number(ms[4]["value"])-100*(3-done)/3)>.01:
        raise ValueError
    for m,valid in zip(ms,[hits>0,hits>=3,done>0]):
        if valid:
            number(m["value"],361)
        elif m["value"] is not None:
            raise ValueError
    choices=[f"9个节拍中有{hits}次按时握紧，3次长按中有{done}次按时握紧并松开"]
    if hits:
        late=sum(t>0 for t in timing)
        early=sum(t<0 for t in timing)
        choices.append(f"9个节拍中有{hits}次握紧落在目标时间内，其中{late}次稍晚、{early}次稍早")
    if done>=2 and (all(t>0 for t in releases) or all(t<0 for t in releases)):
        choices.append(f"3次长按中有{done}次按时完成，这{done}次松手都比提示{'晚' if releases[0]>0 else '早'}一点")
        if hits==9 and done==3 and scores[2]==min(scores):
            choices.reverse()
    return choices,hits,dict(hits=hits,holds=done,late=sum(t>0 for t in timing),metrics=[m['value'] for m in ms])


def analyze(payload, selector=None):
    try:
        game=payload["game"]
        source=payload["source"]
        if source not in ("USB","Practice") or payload.get("completed") is not True:
            raise ValueError
        side={"Left":"左手","Right":"右手"}[payload["hand"]]
        choices,value,features=describe(game,payload["ft"])
        prior=[number(x,100 if game==BALLOON else 9) for x in payload.get("prior",[])[:5]]
    except (TypeError,ValueError,KeyError,IndexError,AttributeError,OverflowError):
        return dict(text=INVALID,method="invalid")
    practice=source=="Practice"
    prefix="模拟操作（不代表手部机能）：" if practice else "本局"+side+"："
    trend=""
    if prior:
        ref="上次" if len(prior)==1 else f"前{len(prior)}次同条件记录的中位数"
        d=round(value-median(prior),1)
        label,unit=("达标时间占比","个百分点") if game==BALLOON else ("按时握紧","次")
        if game==RHYTHM and len(prior)%2==0 and not float(d).is_integer():
            ref="上次"
            d=value-prior[0]
        trend=f"；{label}与{ref}相同" if d==0 else f"；{label}比{ref}{'多' if d>0 else '少'}{abs(d):g}{unit}"
    options=[prefix+c+trend+"。" for c in choices]
    idx=0
    method="local"
    if selector and payload.get("external_consent") is True and not practice and len(options)>1:
        try:
            pick=selector(options)
            if type(pick) is int and 0<=pick<len(options):
                idx,method=pick,"deepseek"
        except Exception:
            pass
    return dict(text=options[idx],method=method,value=value,features=features,prior_count=len(prior))


def select_feedback(options):
    from config import llm
    answer=llm.bind(timeout=6).invoke([
        ("system","从本局游戏的候选反馈中选一句最容易读懂、最能说明动作表现的话。仅返回从0开始的整数序号。"),
        ("human",json.dumps(options,ensure_ascii=False))])
    return json.loads(answer.content)
