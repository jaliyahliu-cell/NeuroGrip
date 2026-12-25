import unittest
import sqlite3
from tempfile import TemporaryDirectory
from pathlib import Path
from datetime import date
from zipfile import ZipFile
from io import BytesIO
import json

from coach import load_chat,save_chat
from history_export import chats,download_bytes,in_range,session_rows


class ExportTests(unittest.TestCase):
    def test_archive_and_isolation(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)/"test.sqlite3"
            for pid in ("A","B"):
                thread,_,version=load_chat(path,pid)
                save_chat(path,pid,thread,[[pid,"old",""]],version)
            save_chat(path,"A","new",[],load_chat(path,"A")[2],archive=True)
            save_chat(path,"A","new",[["=1+1","answer","",1700000000]],load_chat(path,"A")[2])
            db=sqlite3.connect(path)
            query=lambda sql,args=():db.execute(sql,args).fetchall()
            rows=chats(path,query,"A")
            self.assertEqual([r["Question"] for r in rows],["=1+1","A"])
            self.assertEqual([r["Question"] for r in chats(path,query,"B")],["B"])
            day=date.fromisoformat(rows[0]["Date"][:10])
            self.assertEqual(in_range(rows,day,day),rows[:1])
            data={"AI Chats":rows[:1]}
            self.assertEqual(json.loads(download_bytes(data,"JSON")),data)
            with ZipFile(BytesIO(download_bytes(data,"CSV"))) as z:
                self.assertEqual(z.namelist(),["AI_Chats.csv"])
                self.assertIn("'=1+1",z.read("AI_Chats.csv").decode("utf-8-sig"))
            db.close()

    def test_game_inputs(self):
        rows=session_rows([dict(game_id="balloon_flight",source=source,finished="2026-12-19",
             score=75,duration_s=20,accuracy_pct=88) for source in ["USB","Practice"]],None)
        self.assertEqual([r["Input"] for r in rows],["USB","On-screen"])
