"""Session-only demo progress. No clinical thresholds, changes to the device or saved plan."""
import streamlit as st
from uuid import uuid4

GAMES = ("balloon_flight", "rhythm_training")


def accept_reply(state, data):
    targets = data.get("demo_targets")
    if data.get("paused"):
        state["demo_paused"] = True
    valid = (isinstance(targets, dict) and set(targets) == set(GAMES)
             and all(type(n) is int and n > 0 for n in targets.values()))
    if not valid or state.get("demo_paused"):
        state.pop("round_goals", None)
        return
    previous = state.get("round_goals")
    if previous and previous["targets"] == targets and previous["owner"] == state["profile"] and (not data.get("task_id") or data["task_id"]==previous.get("task_id")):
        return
    state["round_goals"] = dict(task_id=data.get("task_id") or uuid4().hex,owner=state["profile"], targets=targets.copy(),
                               finished={game: set() for game in GAMES})


def current(state):
    plan = state.get("round_goals")
    if plan and plan["owner"] == state["profile"] and not state.get("demo_paused"):
        return plan


def completed(state, game, result_id):
    plan = current(state)
    if plan and game in GAMES and result_id:
        results = plan["finished"][game]
        if len(results) < plan["targets"][game]:
            results.add(result_id)


def render_progress(state, *, compact=False):
    plan = current(state)
    if not plan:
        return
    zh = state.get("goal_zh", False)
    names = ("热气球", "节奏大师") if zh else ("Balloon Flight", "Rhythm Training")
    if not compact:
        st.markdown("**本次演示目标**" if zh else "**Demo round goals**")
    cols = [st, st] if compact else st.columns(2)
    done = True
    for col, game, name in zip(cols, GAMES, names):
        count = len(plan["finished"][game])
        total = plan["targets"][game]
        done &= count >= total
        col.progress(count/total, text=f"{name}  ·  {count} / {total}")
    if done:
        st.success("两项演示目标均已完成。" if zh else "Both demo goals complete.")
        if not compact and st.button("查看综合反馈",key="open_task_review"):
            state.page="AI Assistant"
            st.rerun()
    elif not compact:
        st.caption("仅统计本次任务完成的游戏局数。可随时退出。" if zh else
                   "Only rounds finished during this task count. You can stop at any time.")
