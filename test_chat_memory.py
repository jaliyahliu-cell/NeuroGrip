from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from coach import load_chat, save_chat, recent_turns


class ChatMemory(unittest.TestCase):
    def test_restore_isolate_and_reset(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"test.sqlite3"
            thread,dialog,version=load_chat(path,"A")
            dialog.append(["QuestionExample","AnswerExample","AttachmentExample"])
            self.assertTrue(save_chat(path,"A",thread,dialog,version))
            self.assertNotIn(b"QuestionExample",path.read_bytes())
            self.assertEqual(load_chat(path,"B")[1],[])
            resumed,turns,version=load_chat(path,"A")
            self.assertEqual((resumed,turns),(thread,dialog))
            self.assertTrue(save_chat(path,"A","new",[],version))
            self.assertFalse(save_chat(path,"A",thread,dialog,version))
            self.assertEqual(load_chat(path,"A")[:2],("new",[]))

    def test_context(self):
        from unittest.mock import patch
        now=2000000
        week=7*86400
        turns=[("legacy","old",""),("expired","old","",now-week),
               ("inside","reply","private",now-week+1),("future","reply","",now+1)]
        with patch("coach.time.time",return_value=now):
            self.assertEqual(recent_turns(turns),[{"user":"inside","assistant":"reply"}])
            self.assertEqual(len(recent_turns(turns+[("recent","answer","",now)]*25)),20)
