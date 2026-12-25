"""Offline tests with synthetic trace data. Run python -m unittest test_training_feedback (requires Node)."""
import json, sqlite3, subprocess, unittest
from unittest.mock import patch
from pathlib import Path
import training_bridge as bridge
from training_analysis import analyze, BALLOON, RHYTHM

JS = """
const balloon=require('./games/website/games/shared/ft.js')
const rhythm=require('./games/website/games/shared/ft.js')
const notes=Array.from({length:9},(_,i)=>({at:1000+i*1500,duration:i%3===0?500:0}))
const pulse=t=>notes.some(n=>t>=n.at && t<n.at+(n.duration||150))?.6:0
const series=(n,f)=>Array.from({length:n},(_,i)=>[i*50,f(i*50)])
const fly=n=>balloon.calc({game_id:'balloon_flight',samples:series(61+n,t=>t<=50*n?.9:.5)})
const beat=n=>rhythm.calc({game_id:'rhythm_training',notes,samples:series(301,t=>t<1500*n?0:pulse(t))})
console.log(JSON.stringify([fly(20),fly(0),beat(0),beat(1),beat(9)]))
"""

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.samples=json.loads(subprocess.check_output(["node","-e",JS],cwd=Path(__file__).parent))
    def data(self,i=0):
        return dict(ft=self.samples[i],hand="Left",source="USB",completed=True,game=BALLOON if i<2 else RHYTHM)
    def test_curve(self):
        result=analyze(self.data())
        self.assertEqual(result["value"],75)
        self.assertAlmostEqual(result["features"]["above"],25)
        self.assertAlmostEqual(result["features"]["change_pp"],-20)
    def test_rhythm(self):
        for i,n in [(2,9),(3,8),(4,0)]:
            self.assertEqual(analyze(self.data(i))["value"],n)
    def test_invalid(self):
        for change in [dict(completed=False),dict(ft={"error":"bad"}),dict(hand=""),dict(game=RHYTHM)]:
            self.assertEqual(analyze(self.data()|change)["method"],"invalid")
    def test_consent(self):
        hits=[]
        def choose(options):
            hits.append(options)
            return 1
        analyze(self.data(),choose)
        analyze(self.data()|dict(source="Practice",external_consent=True),choose)
        self.assertFalse(hits)
        d=self.data()|dict(external_consent=True)
        self.assertEqual(analyze(d,choose)["method"],"deepseek")
        self.assertEqual(analyze(d,lambda x:999)["method"],"local")
        self.assertEqual(analyze(d,lambda x:1/0)["method"],"local")
    def test_history(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        def query(sql,args=()):
            return db.execute(sql,args).fetchall()
        query("CREATE TABLE game_details(id,profile,game,source,details)")
        query("CREATE TABLE game_runs(session_id,user_id,game_id,state,device_id,channel)")
        def run(i,who="A",hand="Left",device="A",source="USB"):
            sid=str(len(query("SELECT id FROM game_details")))
            d=self.data(i)
            query("INSERT INTO game_runs VALUES(?,?,?,'finished',?,'hall_raw')",(sid,who,d["game"],device))
            out=bridge.attach(query,who,sid,d["game"],source,dict(ft=d["ft"],hand=hand),False)
            query("INSERT INTO game_details VALUES(?,?,?,?,?)",(sid,who,d["game"],source,json.dumps({"coach":out})))
            return out
        with patch.object(bridge,"request_feedback",analyze):
            self.assertEqual(run(0)["prior_count"],0)
            for args in [dict(who="B"),dict(hand="Right"),dict(device="B"),dict(source="Practice")]:
                self.assertEqual(run(0,**args)["prior_count"],0)
            self.assertEqual(run(2)["prior_count"],0)
            self.assertIn("25个百分点",run(1)["text"])
            self.assertEqual(run(0)["prior_count"],2)
            for _ in range(6):run(1)
            self.assertEqual(run(1)["prior_count"],5)
    def test_offline_save_replay_and_history(self):
        import ast,types,round_goals
        app=Path(__file__).with_name("user_app.py")
        tree=ast.parse(app.read_text(encoding="utf8"))
        tree.body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in ("save_game","game_report")]
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        def query(sql,args=()):
            return db.execute(sql,args).fetchall()
        query("CREATE TABLE game_details(id PRIMARY KEY,profile,game,source,finished,score,seconds,metric,details,samples)")
        query("CREATE TABLE ft_pairs(balloon,rhythm,total)")
        class State(dict):
            __getattr__=dict.__getitem__
            __setattr__=dict.__setitem__
        s=State(profile="test",game_sid=None,game_id=BALLOON,training_hand="Left",visit="v")
        stub=unittest.mock.MagicMock()
        ns=dict(input_name=lambda x:"On-screen" if x=="Practice" else x,query=query,s=s,json=json,round_goals=round_goals,training_bridge=bridge,stats=stub,st=stub)
        exec(compile(tree,str(app),"exec"),ns)
        with patch.object(bridge.HTTPConnection,"request",side_effect=ConnectionError):
            for i in [0,0,1]:
                ns["save_game"](dict(id=str(i),details={"ft":self.samples[i]},samples=[],score=1,metric=1,seconds=3))
        self.assertEqual(len(query("SELECT id FROM game_details")),2)
        self.assertIn("模拟操作",s.round_feedback)
        self.assertIn("25个百分点",s.round_feedback)
        ns["game_report"](dict(game_id=BALLOON,accuracy_pct=1,score=1,duration_s=3,session_id="1",source="Practice"))
        stub.info.assert_called_with(s.round_feedback)
