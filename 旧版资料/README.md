# NeuroGrip 1.0 · Patient profiles

## 新增患者档案

这是完整 Windows 平台，包含 FT-1 游戏。新包不含用户数据、虚拟环境、模型或设备配置。默认用户端 8534，开发端 8535，API 8010。不要同时从两个版本连接同一 USB 设备。

- 首次使用请完整解压，双击 Setup.bat（需要已安装 Python 3.13 和可访问 PyPI 的网络），再双击 Start_User.bat。已有兼容 Python 环境也可在项目目录执行 python launch.py user。
- 输入 Profile ID 登录，进入 History，首次保存评估、计划或个人资料时自动按 Profile ID 建档。无需密码，知道 ID 即可访问。只使用虚构资料。
- Sessions 查看训练记录、患手、目标和最近计划。Details 编辑个人资料、惯用手、患手、损伤和目标。Assessments 追加评估记录。Rehab plan 记录已有训练计划，每次保存保留历史。表单只用于记录，不进行医疗判断，不会自动改变训练、向模型发送或读取外部报告。
- patients.patient_id 对应 sessions.profile、game_runs.user_id 及 game_details.profile，区分大小写。评估与计划通过外键引用 patients。新建档案不更改既有训练。未创建档案也可以照常使用旧功能。
- 新档案使用本机 live.key 派生密钥加密，备份数据库时请单独保管该文件。旧版口令档案请使用原版打开。ID、时间和训练历史未加密。
- 沿用 v0.9 记录：先关闭所有旧版和新版进程，再通过旧库的 SQLite 备份创建新目录中的 live.sqlite3，切勿覆盖已经使用的新库。示例在未启动过的新版目录中运行（替换路径）：

```powershell
python -c "import sqlite3,pathlib; src=pathlib.Path(r'C:\YOUR_FOLDER\live.sqlite3'); dst=pathlib.Path('live.sqlite3'); assert src.is_file() and not dst.exists(); a=sqlite3.connect(src.as_uri()+'?mode=ro',uri=True); b=sqlite3.connect(dst); a.backup(b); b.close(); a.close()"
```

- 只在首次打开 History 时补建新表。请保护好原数据库与备份。旧端口的浏览器登录不会跨端口自动同步。

## 0.9 更新与验收

基于 NeuroGrip-v0.8-NG1-Replay.zip。先退出旧版串口连接，避免占用同一个 COM 口。新版使用独立目录和端口，不自动迁移旧档案、历史和登录状态。

1. 在 Games 选择 Left 或 Right，再开始游戏。New session 开始另一组训练，可重新选手。未连接或未完成校准时为 Practice。
2. USB 游戏中点「退出本局」后，未完成局不计成绩。松开球，点「再来一局」自动开始新场次。正常结算后也可直接重开。断线时返回 Games 并重新连接校准。
3. 在 History 展开单局对照游戏分和 FT-1 分。信号或采样不符合分析要求时不计算 FT-1。双游戏仅匹配同档案、同手、同一天、同组训练、同输入的未配对记录，USB 还检查通道和设备标识。每种游戏优先选最近一局，确认后保存两分的四舍五入均值。FT-1 仅描述游戏表现。
4. Home 展示最近有效 FT-1 成绩。AI Assistant 需勾选分享摘要并同意发送，外部模型需单独配置。Developer 统计有效 FT-1 局数。
5. 两个 games 子目录是 FT-1 原文件。通过平台访问时，服务端返回合入 Replay 控制逻辑的 replay-ft1.js。直接双击游戏 HTML 不会加载平台联动功能。未修改 NG1 帧、校准门槛和串口读取逻辑。

## USB 游戏连续训练

热气球和节奏训练都支持原页重开。成绩提交成功后，在结算弹窗点「再来一局」。关闭弹窗后，游戏顶部仍有「再来一局」和「查看记录」。新一局使用相同账号、游戏和当前已校准的 USB 输入，创建独立的场次编号并自动开始。请先松开球。若提交失败，请先重试提交。若 USB 断开，恢复连接和校准后重试。

## 启动

在 Windows 上完整解压。首次在新电脑使用时，在项目目录运行 python -m venv .venv 及 .venv\Scripts\python.exe -m pip install -r requirements.txt。电脑需正确安装开发板的 USB 驱动。请使用支持数据传输的 USB 线。

| 启动文件 | 打开内容 |
|---|---|
| Start_User.bat | 患者端 http://127.0.0.1:8534 |
| Start_Developer.bat | 独立 USB 调试端 http://127.0.0.1:8535 |
| Start_All.bat | 两个网页 |

两个 Streamlit 进程具有独立入口、导航和会话，无页面间互跳。共用本机后端 http://127.0.0.1:8010 、同一条串口连接及 live.sqlite3。端口只监听回环地址。这里没有账号权限隔离，同一台电脑的其他使用者可直接打开已启动的调试端或 API。不要录入患者身份信息。只需用户端时请单独启动 Start_User.bat。

打开启动窗口后请保持窗口运行。按 Ctrl+C 关闭本次启动的前端。两个前端服务都停止约 30 秒后后台退出。仅关浏览器标签页不会结束服务。若已经运行，双击同一入口会复用服务。不要同时双击多个启动脚本，两个界面一起使用请运行 Start_All.bat。

## ESP32-S3 与 NG1 首次联调

1. 使用硬件同学确认过的 ESP32-S3 固件。连接 OTG USB-C / Hardware CDC，先关闭串口监视器、旧版平台的串口连接以及其他占用端口的网页。仅由 Python 读取串口。请勿启用预留肌电通道。
2. Developer → Scan ports → 选择 COM → Connect。115200，8N1，标称 50 Hz。以收到有效帧为在线条件。首轮选择 Hall G4，FSR G5 经硬件验证后可单独选用，EMG G6 仅预留。原始值 0 有效，N/A 代表未接入或无效。
3. 放松静止 1 秒，点 Set rest。保持可重复的中等握紧位置稳定 1 秒，点 Set held，随后松开至 15% 或以下。每个端点取最近 15 帧中位数。Hall 以四分位距和三个连续 5 帧分组的中位数极差中较大者估计波动，端点差必须大于 15 且大于两端最大波动的 3 倍。相对输入采用 7 帧中值滤波，原始数据保留。FSR 仍使用原峰峰值判据。软件门槛需在实机验证。切换通道、重连或服务重启后需重新 Set rest。
4. 选择 Record 30 s bench test，做 5 次完整握放。检查约 1500 帧、5 次完成、松手回落、无缺帧。Download bench CSV 导出，开始下一次采集前先下载。中断会保留本次部分数据到下次采集或服务退出。Capture buffer 只包含当前段最近 2400 帧。台架测试和用户历史独立。
5. 结束台架测试后进入用户端 Games。确认 USB 模式，完成一局，在 History 检查通道和成绩。无硬件可使用原有 Practice 游戏，记录与 USB 分开。缺帧或控制通道无效时中止当前局，放松后重新开局。500 ms 无有效数据、时钟或序号回退、断连时结束该段，重新校准。启动后不会自动打开串口。

## NG1 数据格式

单向 ASCII，每行 NG1,t_ms,seq,hall_raw,fsr_raw,emg_raw，LF 或 CRLF，无表头。时间和序号为 uint32，三路 ADC 为 0–4095，-1 转 null，CSV 导出为空。序号跳跃或间隔超 40 ms 标记 gap，完全重复帧忽略。grip 为 clamp(100 × (raw − rest)/(held − rest), 0, 100)，为相对控制量，不代表物理力或位移。30% 进入握紧，15% 释放。游戏兼容字段 normalized_force 为 grip/100。实测来源 live，模拟样例仅在独立测试中解析，不接入生产串口。

- GET /api/sensors/latest 返回最新帧。GET /api/developer/status 返回通道、校准、录制、有效帧、重复帧、缺帧事件、重启、超时等信息。计数从服务启动开始累计。
- POST /api/ng1/calibration/rest?control=hall_raw 和 POST /api/ng1/calibration/held?control=hall_raw。FSR 使用 fsr_raw。
- POST /api/ng1/test 开始 30 秒台架采集。GET /api/ng1/record.csv 下载。
- 开发测试另装 httpx，再在本目录运行 python -B test_ng1.py "F:/Downloads/NeuroGrip-NG1.zip"。不传压缩包路径时仅运行内置协议测试。使用临时数据库，不访问设备。

## 联调路径
- http://127.0.0.1:8010/docs 查看接口。GET /api/usb/ports 和 /api/usb/status 查询实际串口与连接状态。POST /api/usb/connect 接收 port、baud，POST /api/usb/reconnect 重连，POST /api/usb/disconnect 断开。
- GET /api/device/status 表示数据是否可用。GET /api/developer/status 获取最近事件及系统状态。GET /api/developer/frames 读取内存缓冲。
- 游戏继续使用 /api/games/sessions 和 /api/games/results，端口已改为 8010。读取 ws://127.0.0.1:8010/ws/sensors?session_id=会话编号。两个页面的外部资源均使用相对路径。
- GET /api/users/{user_id}/sessions 查训练编号。GET /api/training/{sid}/results 读取 grip_pct，相同的 pressure_pct 为旧接口兼容字段。向 /api/motion/results/{sid} 或 /api/ai/results/{sid} POST 外部模型的 model 和 text 字段，GET 同一路径读取结果。没有内置模型或生成的训练建议。

## AI Assistant 文字与附件对话（暂定适配协议）

用户端顶部 AI Assistant 和首页 Open AI Assistant 通向同一页。未配置时可写问题，不会调用模型。模型服务不包含在项目中。仅在确认组员服务采用本协议后，在 coach.py 同目录创建纯文本 agent.port，内容仅为服务端口数字，点击 Check connection。请求固定发往 127.0.0.1，不自动跟随重定向。

- GET /health 返回 HTTP 200 及 {"status":"ok"} 表示可用。
- POST /chat 接收 JSON 字段 session_id（每次请求使用独立随机编号，由平台提供上下文）、channel（text）、language（en-US）、patient_text（用户消息）、processing_consent（true）。用户勾选后另传 practice_summary（英文摘要字符串）。有上下文时，patient_text 以 JSON 格式的当前对话中最近 168 小时的问答，不含无时间戳的旧记录作为前缀（每条最多 1500 字符），随后是当前输入。不会自动重发附件、摘要字段、Profile ID 或原始传感器流，历史问答本身可能包含相关信息。附件规则见下文。
- 返回 HTTP 200 JSON，必填 summary_text（非空字符串），可选 follow_up_question（字符串）。界面只展示文字，不执行任务或改变训练参数。请求超时 60 秒。登录后，成功问答和分享摘要按 Profile ID 保存在 live.sqlite3 的 assistant_memory 表，用 live.key 加密，下次打开自动恢复。访客仅限当前会话。New conversation 确认后换会话编号并清空当前 ID 的本机对话，不负责清除模型端记录。
- 这是自由对话接口草案，与字段表中的正式病历输入、游戏任务和成绩接口分开。需要 AI 组确认服务接口、上下文保留与删除方式。仅供课程演示，不要输入真实病历或身份资料。

## 档案登录

用户端顶部输入非实名 Profile ID 后点击 Sign in。同一浏览器和相同地址会记住档案，点击 Sign out 清除本地选择并同步退出同源标签页，已保存的训练记录仍保留。正式进行基础训练时，先结束或停止训练再退出。清除站点数据或使用隐私窗口可能导致需要重新输入。此功能仅供本地演示，无密码验证，知道编号即可访问对应档案。


## AI Assistant 附件接口草案

- 安装最新版项目依赖后，在 AI Assistant 选择 Upload PDF or photo 或 Take photo。相机需要浏览器授权。每条消息可选一份未加密 PDF、JPEG 或 PNG，应用检查上限 10 MiB、照片 2500 万像素。上传控件先将文件交给本地 Streamlit 进程以供检查，不写入训练数据库。发送前可用文件旁的叉号移除、清除拍摄画面或取消当前附件模式。请使用已去除身份信息的文件，原文件可能带有元数据。
- 组员的 GET /health 需返回 {"status":"ok","attachments":true} 才开放带附件发送。只支持文字的服务无需更改。选中附件时可不填文字。用户确认并提交后，平台先 POST /files，正文为原始二进制，Content-Type 为 application/pdf、image/jpeg 或 image/png。约定成功返回 HTTP 200 和非空字符串字段 file_id。
- 随后向 /chat 的 JSON 增加 source=file、file_id、mime_type，patient_text 可为空。聊天请求只含引用。Agent 负责解析、访问限制、过期清理和删除文件。若第二步失败，Agent 可能已收到文件。该接口不代表已接入 OCR 或正式病历授权流程。

## Games and History

Open the user app at http://127.0.0.1:8534 and sign in. Games uses Practice when the ball is unavailable and USB after calibration. Finish a round and use View history. Completed rounds launched from Games are grouped by profile and input in the local SQLite database. USB scores come from the game service. Practice results are not device measurements. Browser data from standalone sessions without a profile is not imported. The original games still keep their own local browser storage. Use demo profiles on shared computers.

The platform provides game_panel/index.html, games/standalone.html and games/platform.css. The original files under games/balloon_flight and games/rhythm_training remain unchanged.
