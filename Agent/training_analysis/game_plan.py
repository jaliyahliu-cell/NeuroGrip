"""Read-only allocation of attention within the existing demo, never a prescription."""
from .session_review import B,R,TARGETS


def next_games(payload, excluded=0):
    return recommendation(payload,excluded)[0]


def recommendation(payload,excluded=0):
    rows=payload["valid_rounds"]
    history=payload["history"]
    label=f"热气球 {TARGETS[B]} 局、节奏大师 {TARGETS[R]} 局"
    if not rows or excluded:
        return ("仅供演示的默认安排为"+label+"。本次缺少完整、可比的实测数据，暂不调整局数或侧重。"
                "下次先核对训练手侧和传感器连接。"),None
    if any(len(v)==3 and v[0]>v[1]>v[2] for v in history.values()):
        return "有指标在三个可比训练日逐次下降。先与康复师核对后续安排，本次不推荐新的游戏局数。",None
    b=[x for x in rows if x["game"]==B]
    r=[x for x in rows if x["game"]==R]
    if len(b)!=TARGETS[B] or len(r)!=TARGETS[R] or any(x["mode"]!="USB" for x in rows):
        return "记录不完整，暂不调整原安排。",None
    base="下次演示沿用"+label+"。"
    force="热气球两局都关注能否持续握稳。"
    if all(x["below"]>x["above"] for x in b):
        force="两局热气球偏离时都以力度偏低为主，下次关注保持过程中力度何时掉出范围。"
    elif all(x["above"]>x["below"] for x in b):
        force="两局热气球偏离时都以力度偏高为主，下次关注保持过程中何时用力过多。"
    timing="节奏大师前两局关注按时握紧，后两局关注握住后按时松开。"
    if all(x["completed_holds"]<=x.get("hold_starts",-1)<=3 for x in r):
        starts=sum(x["hold_starts"] for x in r)
        done=sum(x["completed_holds"] for x in r)
        missed_start=3*len(r)-starts
        missed_end=starts-done
        if missed_end>missed_start:
            timing="持续抓握时，按时开始后未记录到按时松开的情况更多。节奏大师前 3 局重点关注松手时机，第 4 局关注完整握放。"
        elif missed_start>missed_end:
            timing="持续抓握时，未按时开始的情况更多。节奏大师前 3 局重点关注发力时机，第 4 局关注完整握放。"
    return base+force+timing,TARGETS.copy()
