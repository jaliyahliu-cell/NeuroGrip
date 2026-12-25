# NeuroGrip v1.8.0

Windows 团队演示版，包含 USB 康复球接入、训练游戏、AI Assistant、训练跟踪和开发者控制台。

## 快速启动

1. 安装 Git LFS 和 64 位 Python 3.12。用 Git 克隆本仓库后进入项目目录，执行 `git lfs pull` 下载语音模型。
2. 首次联网运行 `Setup.bat`，等待两个 Python 环境安装完成。
3. 需要在线 AI 时，将 `Agent/.env.example` 复制为 `Agent/.env` 并填写自己的 DeepSeek 密钥，或设置环境变量 `DEEPSEEK_API_KEY`。
4. 运行 `Start_User.bat` 打开用户端。硬件调试使用 `Start_Developer.bat`。请保持启动窗口打开。

演示仅使用虚构档案。请勿上传本机数据库、密钥或个人记录。升级前备份原安装目录，尤其是配套的 live.sqlite3 和 live.key。

详见 [使用说明](使用说明.txt) 和 [训练数据库升级说明](训练数据库升级.txt)。
