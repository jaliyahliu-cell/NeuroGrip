"""将已校验的反馈和方案选择写成患者可直接阅读的短句。不新增模型请求。"""
import re


_TEXT = {
    "goal": ("您的目标是「{}」。", "Your goal is “{}”.", "Ваша цель — «{}»."),
    "assisted": ("上次您需要别人帮忙。", "You needed help last time.", "В прошлый раз вам понадобилась помощь."),
    "independent": ("上次您独立完成了。", "You did it on your own last time.", "В прошлый раз вы справились самостоятельно."),
    "incomplete": ("上次您没能完成。", "You did not finish last time.", "В прошлый раз завершить задачу не удалось."),
    "not_attempted": ("您上次还没尝试。", "You haven’t tried it yet.", "Вы пока не пробовали."),
    "wait": ("不用特意尝试。以后有机会时，再记下是否需要帮忙。",
             "No need to try now. Next time it comes up, note if you need help.",
             "Сейчас пробовать не нужно. В следующий раз отметьте, понадобилась ли помощь."),
    "chopsticks": ("回想一下，最难的是对准菜、夹住菜，还是把菜放下？记下这一步就好。",
                   "What was hardest with chopsticks — lining them up, picking up the food or letting go? Note that step.",
                   "Что труднее всего при еде палочками — нацелиться, захватить еду или отпустить её? Запишите этот шаг."),
    "fine_task": ("回想一下，最难的是对准、捏住，还是松开？记下这一步就好。",
                  "Which was hardest — lining up, pinching or letting go? Note that step.",
                  "Что было труднее — прицелиться, захватить или отпустить? Запишите этот шаг."),
    "environment": ("想想哪些物品放近一点会更方便，哪一步可以提前请人帮忙。",
                    "What could you place closer? Which step could someone help with?",
                    "Что можно положить поближе? На каком этапе можно попросить о помощи?"),
    "drink_hold": ("回想上次喝水，是拿起杯子时就握不稳，还是拿了一会儿才滑手？不用重做。",
                   "Think back to your last drink. Did the cup slip when you picked it up or after holding it? No need to repeat.",
                   "Вспомните, когда чашка выскальзывала — сразу или спустя время? Повторять не нужно."),
    "drink_release": ("回想上次放下杯子时，最难的是放稳杯子，还是主动松开手？不用重做。",
                      "When putting the cup down, was placing it or letting go harder? No need to repeat.",
                      "Что было труднее — поставить чашку или разжать пальцы? Повторять не нужно."),
    "drink_daily": ("回想上次喝水，哪一步最需要帮忙？不用特意再试。",
                    "Which step did you need help with when drinking? No need to repeat.",
                    "На каком этапе вам нужна была помощь, когда вы пили? Повторять не нужно."),
    "timeline": ("回想上次的过程，记下最费力的一步。不用重做。",
                 "Think back and note the hardest step. No need to repeat the task.",
                 "Вспомните и запишите самый трудный шаг. Повторять не нужно."),
    "no_game": ("目前还不能确定哪款游戏适合您，这次不安排游戏。",
                "It’s unclear which game fits your goal. No game is scheduled.",
                "Пока неясно, какая игра вам подходит. Игры не назначены."),
    "balloon_flight": ("热气球游戏可用来观察能否握稳，目前还没安排训练。",
                       "The balloon game could track how steadily you hold. No training is scheduled.",
                       "Игра с воздушным шаром может показать устойчивость захвата. Тренировка не назначена."),
    "rhythm_training": ("节奏游戏可用来观察能否跟着节拍松手，目前还没安排训练。",
                        "The rhythm game could track releasing on the beat. No training is scheduled.",
                        "Игра с ритмом может показать, удаётся ли разжать пальцы в такт. Тренировка не назначена."),
    "stop": ("请遵循医嘱。如有新的不适或不适加重，请停下并联系医生。",
             "Follow your care instructions. Stop and contact your clinician if discomfort starts or worsens.",
             "Следуйте указаниям врача. При новом или усилившемся дискомфорте остановитесь и свяжитесь с врачом."),
}


def patient_brief(*, language, goal, outcome, activity, game, task=None, focus=None, history_note="", reflection=None):
    index = ("zh", "en", "ru").index(language)

    def text(key):
        return _TEXT[key][index]

    # 长目标完整保留在 long_term_goal，不截断原意或把多行输入当作新指令。
    label = " ".join(goal.split()).strip("。. ")
    first = []
    if label and len(label) <= (36 if language == "zh" else 90):
        first.append(text("goal").format(label))
    if outcome:
        first.append(text(outcome))
    if language == "zh" and first and label.startswith(("能独立", "独立")) and len(label) <= 36:
        first[0] = f"您希望{label}。"
    if outcome == "not_attempted":
        activity = "wait"
    elif activity == "timeline" and task == "drink" and focus in ("hold", "release", "daily"):
        activity = "drink_" + focus
    elif activity == "fine_task" and re.search(r"筷子|chopsticks|палочк", goal, re.I):
        activity = "chopsticks"
    intro = ("" if language == "zh" else " ").join(first)
    next_step = text(activity) if outcome == "not_attempted" else (reflection or text(activity))
    return "\n".join(filter(None, (intro, history_note, next_step, text(game or "no_game"), text("stop"))))


def with_demo_targets(brief, language, game, notice):
    """Replace only the standalone game line for the web demo. Keep the stop notice."""
    old = _TEXT[game or "no_game"][("zh", "en", "ru").index(language)]
    lines = brief.splitlines()
    if old in lines:
        lines[lines.index(old)] = notice
    else:
        lines.append(notice)
    return "\n".join(lines)
