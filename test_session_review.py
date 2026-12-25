import unittest,sqlite3,tempfile,json
from pathlib import Path
from unittest.mock import patch,Mock
import session_feedback as ui
from training_analysis.session_review import *
from streamlit.testing.v1 import AppTest

class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"test.db"
        self.rows=[]
        with sqlite3.connect(self.path) as db:
            db.execute("CREATE TABLE game_details(id,profile,game,source,finished,details)")
            for i in range(6):
                f=dict(above=1,below=19,inside=80) if i<2 else dict(hits=[9,0,9,2][i-2],holds=int(i==2))
                c=dict(method="local",signature="same",features=f) if i!=3 else {"method":"invalid"}
                game=B if i<2 else R
                self.rows.append(dict(id=str(i),game=game,source="USB",hand="Left",coach=c))
                db.execute("INSERT INTO game_details VALUES (?,?,?,?,?,?)",(str(i),"A",game,"Practice","now",json.dumps(dict(task_id="task",hand="Left",coach=c))))
        db.close()
    def test_summary(self):
        self.assertIsNone(ui.latest(self.path,"B","task"))
        payload=ui.latest(self.path,"A","task")[-1]
        self.assertEqual(payload["excluded"],1)
        self.assertNotIn("signature",json.dumps(payload))
        self.assertTrue(payload["simulation"])
        report=summarize([dict(x,source="Practice") for x in self.rows])
        out=render(report)
        self.assertIn("模拟",out['state'])
        for s in ("20 次","1 次按时握紧并松开","1 局数据不足"):
            self.assertIn(s,out["overall"])
        self.assertNotIn("？",str(out))
        self.assertIn("暂停",render(report,paused=True)["next"])
    def test_mixed(self):
        self.assertIn("左手",render(summarize(self.rows))["state"])
        self.rows[0]["hand"]="Right"
        self.assertNotIn("topics",summarize(self.rows))
        with self.assertRaises(ValueError): summarize(self.rows[:5])
    def test_safety(self):
        report=summarize(self.rows)
        m=Mock()
        m.invoke.return_value.content='{"order":["other"],"wording":[1]}'
        with self.assertRaises(ValueError): select(report,m)
        m.invoke.return_value.content=json.dumps(dict(order=report["topics"][::-1],wording=[2]*len(report["topics"])))
        new=select(report,m)
        self.assertNotEqual(render(report)["next"],render(report,new)["next"])
        self.assertNotIn("signature",str(m.invoke.call_args))
    def test_card_and_cache(self):
        a=AppTest.from_string(f"""import session_feedback as ui
ui.review_card({str(self.path)!r},"A",dialog=[("test","","")],task_id="task")""")
        with patch.object(ui,"model_decision",return_value={"focus":0,"next":0}) as model:
            a.run()
            self.assertFalse(a.exception)
            model.assert_not_called()
            self.assertEqual(len(a.button),1)
            self.assertFalse(a.markdown)
            a.button[0].click().run()
            a.run()
            self.assertFalse(a.exception)
            model.assert_called_once()
            self.assertFalse(a.button)
            self.assertTrue(any("游戏安排" in m.value and "热气球 2 局" in m.value for m in a.markdown))

    def test_cross_day(self):
        from copy import deepcopy
        from training_analysis.patient_review import generate
        def session(day,inside,hits):
            rows=deepcopy(self.rows)
            for i,x in enumerate(rows):
                x["date"]=f"2026-12-{day:02}"
                f=dict(above=0,below=100-inside,inside=inside) if i<2 else dict(hits=hits,holds=1)
                x["coach"]=dict(method="local",signature="same",features=f)
            return rows
        now=session(10,80,5)
        past=[session(10,30,1),session(8,70,6),session(5,50,9)]
        history=ui.trends(now,past,ui.evidence)
        self.assertEqual(history["保持力度达标时间占比"],[50,70,80])
        rep=ui.evidence(now)
        rep["trends"]=history
        facts,data=ui.prepare(rep,ui.tags("左手握不稳水杯"))
        for term in ("逐次提高","逐次降低","不一致"):
            self.assertIn(term,str(facts))
        m=Mock()
        m.invoke.return_value.content='{"focus":1,"next":1}'
        self.assertEqual(generate(data,m)["next"],1)
        m.invoke.return_value.content='手部已恢复正常'
        with self.assertRaises(ValueError):generate(data,m)
        for group in past:
            for x in group:x["coach"]["signature"]="new"
        self.assertFalse(ui.trends(now,past,ui.evidence))
        facts,data=ui.prepare(rep,ui.tags("右手握不稳水杯"))
        self.assertFalse(data["valid_rounds"] or data["history"])
        self.assertIn("本次测的是左手",str(facts))

    def test_simulation_boundary(self):
        rep=ui.latest(self.path,"A","task")[-1]
        facts,data=ui.prepare(rep,ui.tags("右手拿水杯时突然松手。没有握力下降。"))
        self.assertIn("持续握稳",str(facts))
        self.assertNotIn("抓握能力下降",str(facts))
        self.assertFalse(data["valid_rounds"] or data["history"])

    def test_game_focus(self):
        b=dict(game=B,mode="USB",above=2,below=8)
        r=dict(game=R,mode="USB",hold_starts=3,completed_holds=1)
        data=dict(valid_rounds=[b,b]+[r]*4,history={})
        self.assertIn("松手时机",ui.next_games(data))
        r.update(hold_starts=1)
        self.assertIn("发力时机",ui.next_games(data))
        self.assertIn("暂不调整",ui.next_games(data,1))
        data["history"]={"握持":[80,70,50]}
        self.assertNotIn("4 局",ui.next_games(data))
        self.assertIn("仅供演示",ui.next_games(dict(valid_rounds=[],history={})))

    def test_new_chat_cannot_review_old_task(self):
        self.assertIsNone(ui.latest(self.path,"A"))
        with sqlite3.connect(self.path) as db:
            db.execute("""INSERT INTO game_details SELECT 'new'||id,profile,game,source,finished,
                       json_set(details,'$.task_id','new') FROM game_details WHERE id!='5'""")
        db.close()
        self.assertIsNone(ui.latest(self.path,"A","new"))
        self.assertTrue(ui.latest(self.path,"A","task"))
        with patch.object(ui,"model_decision") as model:
            for dialog,task in [([],None),([],"task"),([("test","","")],None),([("test","","")],"new")]:
                a=AppTest.from_string(f"""import session_feedback as ui
ui.review_card({str(self.path)!r},"A",dialog={dialog!r},task_id={task!r})""").run()
                self.assertFalse(a.exception or a.button or a.markdown)
            model.assert_not_called()
