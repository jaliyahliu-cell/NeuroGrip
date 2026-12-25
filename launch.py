import os
from pathlib import Path
import subprocess
import sys
import time
import webbrowser
from urllib.request import urlopen

root=Path(__file__).resolve().parent
os.chdir(root)
if (root/".deps").exists():
    os.environ["PYTHONPATH"]=str(root/".deps")+os.pathsep+os.environ.get("PYTHONPATH","")
apps={"user":8534,"developer":8535}
mode=sys.argv[1] if len(sys.argv)>1 else "all"
selected=apps if mode=="all" else {mode:apps[mode]}
children=[]


def ready(url,marker=b"ok"):
    try:
        with urlopen(url,timeout=1) as r:
            return marker in r.read()
    except OSError:
        return False


def ensure(url,args,marker=b"ok",background=False):
    if ready(url,marker):
        return
    child=subprocess.Popen([sys.executable,"-B","-m",*args],
        creationflags=subprocess.CREATE_NO_WINDOW if background else 0)
    if not background:
        children.append(child)
    for _ in range(60):
        if ready(url,marker):
            return
        if child.poll() is not None:
            break
        time.sleep(.2)
    raise RuntimeError(f"Cannot start {url}. Check requirements and ports.")


try:
    ensure("http://127.0.0.1:8010/health",["shared_backend"],b"neurogrip-ng1",True)
    # Optional local NeuroGrip backend, shared with the desktop integration.
    agent = root / "Agent"
    exe = agent / ".venv/Scripts/python.exe"
    os.environ["NEUROGRIP_AGENT_PYTHON"]=str(exe)
    if "user" in selected and not exe.is_file():
        raise RuntimeError("Run Setup.bat first.")
    if "user" in selected and exe.is_file() and (root/"agent.port").is_file():
        health = "http://127.0.0.1:8017/health"
        if not ready(health,b"attachments"):
            proc = subprocess.Popen([str(exe),"-B","agent_api.py"],cwd=agent)
            children.append(proc)
            for _ in range(60):
                if ready(health,b"attachments") or proc.poll() is not None:
                    break
                time.sleep(.2)
            if proc.poll() is not None:
                children.remove(proc)
    if "user" in selected and not exe.is_file():
        raise RuntimeError("Run Setup.bat first.")
    if "user" in selected and exe.is_file() and (agent/"feedback_api.py").is_file():
        if not ready("http://127.0.0.1:8018/health",b"ng-feedback-v1"):
            worker=subprocess.Popen([str(exe),"-B","feedback_api.py"],cwd=agent)
            for _ in range(40):
                if ready("http://127.0.0.1:8018/health",b"ng-feedback-v1") or worker.poll() is not None:
                    break
                time.sleep(.2)
            if worker.poll() is None:
                children.append(worker)
    for name,port in selected.items():
        url=f"http://127.0.0.1:{port}"
        ensure(url+"/_stcore/health",["streamlit","run",name+"_app.py","--server.headless=true",
                                      "--server.address=127.0.0.1",f"--server.port={port}"])
        print(name,url,flush=True)
        if "--no-browser" not in sys.argv:
            webbrowser.open(url)
    while any(c.poll() is None for c in children):
        time.sleep(1)
except KeyboardInterrupt:
    pass
finally:
    for c in children:
        if c.poll() is None:
            c.terminate()
