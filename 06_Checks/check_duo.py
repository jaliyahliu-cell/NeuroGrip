"""Replay host firmware output in memory. No serial port, server or user database."""
import asyncio,csv,io,sys,textwrap
from pathlib import Path
import altair as alt
root=Path(__file__).resolve().parents[1]
web=root
sys.path.insert(0,str(web))
import sensors as h

async def run():
    lines=(root/'05_Data/Simulation/Duo_G6_SIM.txt').read_bytes().splitlines()
    h.reset()
    for i in range(300):
        h.ingest(f'NG1,{20*i},{i},1039,{150 if i<20 or i>=50 else 1051},-1'.encode())
        if i==19: await h.calibrate("rest","fsr_raw")
        if i==49: await h.calibrate("held","fsr_raw")
    for i,line in enumerate(lines):
        f=line.split(b',')
        f[1]=str((i+300)*20).encode()
        f[2]=str(i+300).encode()
        h.ingest(b','.join(f))
        if i==0: await h.bench()
    assert len(lines)==1500 and h.cycles==5
    h.ingest(b'NG1,36000,1800,1039,150,1950')  # 30 s boundary, not exported
    data=h.diagnostics()
    src=(web/'developer_app.py').read_text(encoding='utf8')
    block=src[src.index('            trace_data='):src.index('            st.altair_chart(trace_data')]
    scope=dict(alt=alt,data=data)
    exec(textwrap.dedent(block),scope)
    chart=scope['trace_data'].to_dict()
    assert chart['transform'][0]['fold']==['hall','fsr','emg']
    assert data['trace'][-1]['emg']==1950 and data['trace'][-1]['fsr']==150
    rows=list(csv.DictReader(io.StringIO((await h.capture()).body.decode())))
    assert len(rows)==1500
    for row,line in zip(rows,lines):
        assert [row[k] for k in ('hall_raw','fsr_raw','emg_raw')]==line.decode().split(',')[3:]
    print('PASS Duo 1500 frames, 5 cycles, Altair chart spec, CSV exact channel match')
asyncio.run(run())

