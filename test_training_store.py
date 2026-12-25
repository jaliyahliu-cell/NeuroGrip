import json
import sqlite3
import unittest
import tempfile
from pathlib import Path
import subprocess

import training_store as store
from patients import local_key,unlock

class TrainingStore(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/"test.sqlite3"
        self.db=sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE game_details(id PRIMARY KEY,profile,game,source,finished,details)")
        self.db.execute("INSERT INTO game_details VALUES ('legacy','A','legacy','Practice','2020-01-01','{}')")
        self.db.commit()
        store.init(self.path)
        store.init(self.path)
        self.task=dict(task_id="t",demo_targets=dict(zip(store.GAMES,[2,4])))
        store.restore(self.path,"A",self.task)

    def rows(self,table):
        return self.db.execute("SELECT * FROM "+table).fetchall()

    def add(self,day,i,v=90,who="A",source="USB",hand="Left",device="cal1",invalid=False):
        g=store.GAMES[i]
        rid=str(len(self.rows("game_details")))
        sign=json.dumps([hand,[device,"hall_raw"],[i],"FT-1.v1"])
        ft=dict(version="FT-1",game_id=g,metrics=[dict(value=v)]*(3 if i==0 else 5))
        data=dict(hand=hand,task_id="t",ft=ft,coach=dict(method="invalid" if invalid else "local",value=1,signature=sign))
        self.db.execute("INSERT INTO game_details VALUES(?,?,?,?,?,?)",(rid,who,g,source,day,json.dumps(data)))
        self.db.commit()

    def test_upgrade_progress_and_advice(self):
        self.assertEqual(len(self.rows("game_details")),1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0],7)
        for i in [1,0,1,0,1,1]:self.add("2026-01-01",i,source="Practice")
        store.update(self.path,"A","t")
        original=self.rows("training_tasks")
        self.assertEqual(original[0][7],"completed")
        self.assertEqual(json.loads(original[0][6])[0],store.GAMES[1])
        for choice in [None,dict(focus=0,next=0),dict(focus=0,next=0)]:
            store.review(self.path,"A","t","v",["privateNote"],dict(valid_rounds=[],options=["privateAdvice"],history={}),choice,0,"demo",None)
        self.assertEqual(self.rows("training_tasks"),original)
        self.assertEqual(len(self.rows("training_feedback")),2)
        self.assertEqual(len(self.rows("game_advice")),2)
        self.assertIsNone(self.rows("game_advice")[0][4])
        self.assertNotIn(b"privateNote",self.path.read_bytes())
        self.assertFalse(self.rows("patient_baselines"))
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(),[])

    def test_self_report(self):
        fields=dict(pain=3,fatigue=5,discomfort="secretTest",activity="test",change="ok")
        store.self_report(self.path,"A","t",fields)
        rid,pid,tid,salt,data,_=self.rows("patient_self_reports")[0]
        self.assertEqual(unlock(local_key(self.path,salt),"self:A:"+rid,data),fields)
        self.assertNotIn(b"secretTest",self.path.read_bytes())
        with self.assertRaises(sqlite3.IntegrityError):store.self_report(self.path,"B","t",fields)

    def test_filter(self):
        for i,extra in enumerate([dict(who="B"),dict(hand="Right"),dict(device="other"),dict(invalid=True),dict(source="Practice")],1):
            day=f"2026-01-0{i}"
            self.add(day,0)
            self.add(day,1,**extra)
        store.update(self.path,"A")
        self.assertFalse(self.rows("patient_baselines"))

    def test_monitor_against_js(self):
        rows=[]
        for day in [1,2,3,5,16,17]:
            stamp=f"2026-01-{day:02}"
            for i,g in enumerate(store.GAMES):
                self.add(stamp,i)
                rows.append(dict(gameId=g,userId="A",source="platform",finished=True,startedAt=stamp+"T12:00:00",
                    result=dict(version="FT-1",metrics=[dict(value=90)]*(3+2*i))))
        store.update(self.path,"A")
        store.update(self.path,"A")
        js="const f=require('./games/website/games/shared/monitor.js');console.log(JSON.stringify(f(JSON.parse(process.argv[1]),'A','platform')))"
        report=json.loads(subprocess.check_output(["node","-e",js,json.dumps(rows)],cwd=Path(__file__).parent))
        data=self.db.execute("""SELECT day,sample_count,reference_values,warning_status FROM patient_baselines
            LEFT JOIN anomaly_records ON id=baseline_id ORDER BY day""").fetchall()
        self.assertEqual(len(data),6)
        for (day,n,base,status),r in zip(data,report["days"]):
            self.assertEqual((day,n),(r["date"],r["n"]))
            for x,y in zip(json.loads(base),r["base"]):self.assertAlmostEqual(x,y)
            self.assertEqual(status,"confirmed" if r["confirmedScore"]>report["h"] else "pending" if r["peak"]>report["h"] else None)

