"""Offline integration test with a disposable profile and no network."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest,sqlite3
from streamlit.testing.v1 import AppTest
import coach
from history_export import chats

class Merged(unittest.TestCase):
    def test_history(self):
        root=Path(__file__).resolve().parent
        with TemporaryDirectory() as td:
            db=Path(td)/'demo.sqlite3'
            thread,_,v=coach.load_chat(db,'Demo')
            turns=[['old','reply',''],['new','answer','',1700000000]]
            task={'task_id':'demo','demo_targets':{'balloon_flight':2,'rhythm_training':4}}
            self.assertTrue(coach.save_chat(db,'Demo',thread,turns,v,task))
            _,_,v,restored=coach.load_chat(db,'Demo',include_task=True)
            self.assertEqual(restored,task)
            self.assertTrue(coach.save_chat(db,'Demo','next',[],v,archive=True))
            self.assertIsNone(coach.load_chat(db,'Demo',include_task=True)[3])
            conn=sqlite3.connect(db)
            try:
                query=lambda q,args=():conn.execute(q,args).fetchall()
                archived=chats(db,query,'Demo')
                self.assertEqual([r['Question'] for r in archived],['old','new'])
                self.assertFalse(archived[0]['Date'])
                query('CREATE TABLE sessions(id,profile,finished,mode,samples,channel)')
                query('CREATE TABLE game_runs(session_id,user_id,game_id,channel,device_id,state,finished,score,duration_s,accuracy_pct)')
                for pid,status in [('Demo','finished'),('Demo','exited'),('other','finished')]:
                    query("INSERT INTO game_runs VALUES(?,?,?,?,?,?,?,?,?,?)",
                          (pid+status,pid,'balloon_flight','fsr_raw','demo',status,'2026-12-18',72,30,65))
                conn.commit()
            finally:conn.close()
            source=(root/'user_app.py').read_text(encoding='utf8')
            source=source.replace('Path(__file__)','Path('+repr(str(root/'user_app.py'))+')')
            source=source.replace('DB = Path('+repr(str(root/'user_app.py'))+').with_name("live.sqlite3")','DB = Path('+repr(str(db))+')')
            self.assertNotIn('live.sqlite3',source)
            source=source.replace('identity=profile_bar(key="account_bar")','identity={"profile":"Demo"}')
            with patch('ui.api',side_effect=OSError):
                app=Path(td)/'preview.py'
                app.write_text(source,encoding='utf8')
                a=AppTest.from_file(str(app),default_timeout=10).run()
                self.assertFalse(a.exception)
                self.assertGreaterEqual(len(a.get("iframe")),2)
                a.session_state['page']='History'
                a.run()
                self.assertFalse(a.exception)
                self.assertEqual(a.selectbox[0].options,['All activities','Balloon Flight','Rhythm Training'])
                self.assertEqual(a.selectbox[1].options,['All inputs','USB','On-screen'])
                self.assertEqual(len(a.expander),1)
                self.assertIn('USB',a.expander[0].label)
                a.radio[0].set_value('训练跟踪').run()
                self.assertFalse(a.exception)
                a.slider[0].set_value(4)
                a.text_area[-1].set_value("private update")
                next(b for b in a.button if b.label=="保存自述").click().run()
                self.assertFalse(a.exception)
                self.assertTrue(any("private update" in t.value for t in a.text))
                self.assertNotIn(b"private update",db.read_bytes())
                a.radio[0].set_value('AI Chats').run()
                self.assertFalse(a.exception)
                self.assertEqual(len(a.expander),1)
                a.radio[0].set_value('Export').run()
                a.multiselect[0].select('AI Chats').run()
                a.multiselect[1].select('Archived 1').run()
                self.assertFalse(a.exception)
                self.assertEqual(len(a.get('download_button')),1)
                a.session_state['page']='AI Assistant'
                with patch('coach.request',return_value={"status":"ok","attachments":False}):
                    a.run()
                    self.assertFalse(a.exception)
                    self.assertTrue(any("7-day memory" in item.value for item in a.caption))
                    self.assertTrue(a.get("segmented_control") or a.get("button_group"))

