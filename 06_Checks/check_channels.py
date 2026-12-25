"""Synthetic inputs only, local in-memory parser. Requires Web dependencies."""
from pathlib import Path
import sys, asyncio, csv, io
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import sensors as h

async def run():
    h.reset()
    i=0
    def send(fsr=-1,emg=-1,repeat=1):
        nonlocal i
        for _ in range(repeat):
            h.ingest(f'NG1,{i*20},{i},1039,{fsr},{emg}'.encode())
            i+=1
    send()
    assert h.raw()['fsr_raw'] is None and h.raw()['emg_raw'] is None
    send(100,-1,15)
    await h.calibrate("rest","fsr_raw")
    send(1100,-1,15)
    await h.calibrate("held","fsr_raw")
    send(100,-1)
    assert h.current()['grip']==0
    await h.bench()
    send(600,1900)
    assert h.current()['grip']==50 and h.diagnostics()['trace'][-1]['emg']==1900
    send(100,-1,1499)
    assert h.test_state=='Complete' and len(h.record)==1500
    export=await h.capture()
    rows=list(csv.DictReader(io.StringIO(export.body.decode())))
    assert rows[1]['fsr_raw']=='600' and rows[1]['emg_raw']=='1900'
    assert rows[2]['emg_raw']==''
    send(-1,-1)
    assert h.current() is None
    print('PASS synthetic G5 control, G6 diagnostic trace, CSV export, missing input. No device or disk DB.')
if __name__=="__main__":
    asyncio.run(run())

