"""患者可见文本。引用的病历字段原样保留。生活建议来源见 PLAN.md。"""

# 按中文、英文、俄文排列。游戏只是研究候选，不是可执行任务。
COPY = {
    "hold": (
        "分清困难出现在拿起物品时，还是持续握持时。",
        "Identify whether picking up the object or keeping hold of it is harder.",
        "Отметьте, что сложнее — взять предмет или удерживать его."),
    "release": (
        "分清困难出现在松手时，还是放置物品时。",
        "Identify whether letting go or placing the object is harder.",
        "Отметьте, что сложнее — разжать пальцы или положить предмет."),
    "fine": (
        "找出精细操作中最需要帮助的一步。",
        "Identify the step in the fine motor task where you need the most help.",
        "Отметьте, на каком этапе точной работы пальцами больше всего нужна помощь."),
    "daily": (
        "找出完成生活目标时最容易中断的一步。",
        "Identify the step where you most often have to interrupt the activity.",
        "Отметьте, на каком этапе повседневное действие чаще приходится прерывать."),
    "session": (
        "回顾最近一次自然发生的这项活动，记录最困难的一步和是否需要帮助。无需重做。",
        "Recall the last time you did this activity. Note the hardest step and any help needed. No repeat is required.",
        "Вспомните последний раз, когда вы выполняли это действие. Отметьте самый трудный этап и нужную помощь. Повторять не нужно."),
    "adaptive": (
        "对照平时使用的笔或餐具，看看加粗手柄的款式是否更方便。只在原医嘱允许的日常活动中考虑。",
        "For usual activities already allowed, consider whether a pen or utensil with a thicker handle would be easier to use.",
        "Если обычное занятие уже разрешено, подумайте, удобнее ли будет ручка или столовый прибор с утолщённой рукояткой."),
    "balloon_flight": (
        "候选观察目标为握持时的稳定性，可用处于目标区间的时间占比描述。",
        "Candidate measure of steadiness while holding an object: proportion of time in the target band.",
        "Возможный показатель устойчивости захвата — доля времени в заданном диапазоне."),
    "rhythm_training": (
        "候选观察目标为松手时机，可用对准节拍松手的比例描述。",
        "Candidate measure of release timing: proportion of beats with a release in the target window.",
        "Возможный показатель точности отпускания — доля попаданий в ритм."),
    "home": (
        "提前把常用物品放在方便取用的位置。需要时请他人协助。",
        "Keep frequently used items within easy reach. Ask for help when needed.",
        "Разместите часто используемые вещи в пределах досягаемости. При необходимости попросите помощи."),
    "cts": (
        "留意工作中反复弯腕或用力紧握的环节，尽量减少这些操作。",
        "Identify and reduce tasks that involve repeatedly bending the wrist or gripping hard.",
        "По возможности сократите работу с повторными сгибаниями запястья или сильным сжатием кисти."),
    "arthritis": (
        "把费手的任务分开安排，穿插较轻的任务，提前留出休息时间。",
        "Space out demanding tasks, alternate with lighter ones and plan breaks.",
        "Распределяйте сложные задачи, чередуйте их с более лёгкими и планируйте перерывы."),
    "work": (
        "列出最难完成的工作步骤，和同事讨论可否分工或借助现有工具。",
        "List the hardest work steps and discuss sharing them or using available aids.",
        "Отметьте трудные рабочие операции и обсудите помощь коллег или доступные приспособления."),
    "fine_task": (
        "回想最近一次精细操作，标记困难发生在对准、捏持还是松开的环节。",
        "For the last fine motor task, note whether aligning, pinching or releasing was hardest.",
        "Вспомните последнее точное движение. Что было сложнее — прицелиться, захватить или отпустить?"),
    "environment": (
        "回想上次活动的环境，列出需要挪近的物品和可以提前请人帮忙的步骤。",
        "Think back to the last activity. List what could be placed closer and where help could be arranged.",
        "Вспомните обстановку. Что можно расположить ближе и на каком этапе заранее попросить помощи?"),
    "timeline": (
        "把最近一次活动按动作拆开，标出需要停下或请人帮忙的位置。",
        "Break the last activity into steps on paper. Mark where you paused or needed help.",
        "Разделите последнее действие на этапы и отметьте, где понадобилась пауза или помощь."),
    "rest": (
        "沿用已有医嘱中的活动与休息安排。未明确的动作、频率和时长暂不添加。",
        "Keep to your existing activity and rest instructions. No new exercises, frequency or duration are assigned.",
        "Следуйте имеющимся указаниям по нагрузке и отдыху. Новые упражнения, частота и длительность не назначены."),
    "stop": (
        "以原医嘱为准。有新增或加重的不适时停止活动并联系医生。此草稿不能启动训练。",
        "Follow your original medical instructions. Stop and contact your clinician if discomfort starts or worsens. This draft cannot start training.",
        "Соблюдайте указания врача. При новом или усилившемся дискомфорте остановитесь и свяжитесь с врачом. Этот черновик не запускает тренировку."),
    "record": (
        "下次自然完成同一活动后，记录完成情况、需要的帮助和不适变化。无需为了打卡额外练习。",
        "After the next usual activity, log completion, help needed and any change in discomfort. Do not repeat the task just to log it.",
        "После обычного выполнения действия отметьте результат, помощь и изменения самочувствия. Не повторяйте задание ради записи."),
    "compare": (
        "下次记录时与上次比较，留意哪一步需要的帮助发生了变化。",
        "At the next check-in, compare which steps needed more or less help.",
        "При следующей записи сравните, на каких этапах помощь требовалась больше или меньше."),
    "candidate": (
        "仅有相似项目的研究线索。游戏为待验证候选，未设置训练任务。",
        "Related research only. The game is an untested candidate. No task has been assigned.",
        "Есть данные лишь о похожих проектах. Игра пока не проверена, задание не назначено."),
    "no_game": (
        "未找到同时匹配病种和当前目标的游戏依据，暂不安排游戏。",
        "No matching game evidence for this condition and goal. No game is assigned.",
        "Нет данных об игре для этого диагноза и цели. Игра не назначена."),
    "no_evidence": (
        "现有资料不足，暂不生成方案。请核对报告中的诊断或补充知识库。",
        "Evidence is insufficient for a draft. Check the diagnosis in the report or expand the knowledge base.",
        "Недостаточно данных для плана. Сверьте диагноз с заключением или дополните базу знаний."),
    "db_error": (
        "文献库暂时不可用，未生成草稿。",
        "The knowledge base is unavailable. No draft was generated.",
        "База знаний недоступна. Черновик не создан."),
}
