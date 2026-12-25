"""同版目标的近期生活自评和独立的游戏记录。只比较参与情况，不推断疾病进展。"""
from dataclasses import dataclass


@dataclass(frozen=True)
class History:
    attempts: int
    recent_independent: int
    previous_independent: int | None
    game_rounds: int
    last_game_difficulty: str | None
    pattern: str
    note: str


def summarize(check_ins, rounds=(), language="zh"):
    idx = ("zh", "en", "ru").index(language)
    attempts = [x["outcome"] for x in check_ins if x["outcome"] not in (None, "not_attempted")]
    recent = attempts[-3:]
    n = len(recent)
    count = recent.count("independent")
    before = attempts[-6:-3].count("independent") if len(attempts) >= 6 else None
    pattern = "insufficient"
    if before is not None:
        pattern = "more_independent" if count > before else "less_independent" if count < before else "same_count"
    elif n == 3:
        pattern = "all_independent" if count == 3 else "needs_support" if count == 0 else "mixed"
    notes = []
    if before is not None:
        notes.append((f"前 3 次有 {before} 次独立完成，最近 3 次有 {count} 次。",
                      f"You completed {count} of your last 3 attempts independently, compared with {before} of the previous 3.",
                      f"Самостоятельно выполнено {count} из последних 3 попыток, до этого — {before} из 3.")[idx])
    elif n >= 2:
        notes.append((f"最近 {n} 次尝试中，您有 {count} 次独立完成。",
                      f"You completed {count} of your last {n} attempts independently.",
                      f"Самостоятельно выполнено {count} из последних {n} попыток.")[idx])
    valid = [g for g in rounds if g["reviews"] and g["result"]["state"] == "completed"
             and g["reviews"][-1]["adjustment"]["actual_ratio"] is not None]
    valid.sort(key=lambda g: g["recorded_at"])
    difficulty = None
    if valid:
        review = valid[-1]["reviews"][-1]
        if review["feedback"] and review["adjustment"]["action"] in ("maintain","lower_target","raise_target"):
            difficulty = review["feedback"].get("difficulty")
        size = len(valid)
        notes.append((f"另有 {size} 局有效游戏记录。", f"Separate game log: {size} completed rounds.",
                      f"Отдельно учтены завершённые игры — {size}.")[idx])
    return History(len(attempts), count, before, len(valid), difficulty, pattern, " ".join(notes))


def reflection(history, language):
    # 仅调整回顾问题，不提高难度或频率。游戏难度与日常独立性分开。
    idx = ("zh", "en", "ru").index(language)
    if history.pattern in ("less_independent", "needs_support"):
        return ("回想最近几次，哪一步最常需要帮助？可以提前请谁帮忙？",
                "Which step most often needed help lately? Who could assist with it?",
                "На каком этапе чаще всего нужна помощь? Кто может помочь?")[idx]
    if history.last_game_difficulty == "hard":
        return ("上次您觉得游戏偏难。回想一下，最难的是哪一步？不用重做。",
                "You found the last game hard. Which step was hardest? No need to repeat it.",
                "Прошлая игра показалась сложной. Какой этап был самым трудным? Повторять не нужно.")[idx]
    if history.pattern in ("more_independent", "all_independent"):
        return ("回想独立完成的那几次，哪些准备让这件事更容易？不用额外练习。",
                "What preparation helped you manage on your own? No extra practice is needed.",
                "Что помогло вам справиться самостоятельно? Повторять задание не нужно.")[idx]
    return None
