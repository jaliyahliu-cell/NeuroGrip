"""Isolated storage regression test. Never opens the application database."""
from pathlib import Path
import sqlite3
import tempfile
import unittest

from cryptography.exceptions import InvalidTag
import patients


class Profiles(unittest.TestCase):
    def test_upgrade_and_isolation(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"temp.sqlite3"
            db=sqlite3.connect(path)
            db.execute("CREATE TABLE sessions(id TEXT PRIMARY KEY,profile TEXT,finished TEXT,mode TEXT,samples TEXT,channel TEXT)")
            db.execute("INSERT INTO sessions VALUES('prev','A','2026-01-01','USB','[]','hall_raw')")
            db.commit()
            patients.init(path)
            patients.init(path)
            patients.save(path,"A",None,0,{"Alias":"Legacy"})
            salt=db.execute("SELECT salt FROM patients WHERE patient_id='A'").fetchone()[0]
            key=patients.local_key(path,salt)
            patients.save(path,"B",None,0,{"Exercise":"Test"},"rehab_plans")
            other=patients.local_key(path,db.execute("SELECT salt FROM patients WHERE patient_id='B'").fetchone()[0])
            self.assertEqual(patients.history(path,"B",other,"rehab_plans")[0][1],{"Exercise":"Test"})
            self.assertEqual(db.execute("SELECT sessions.id FROM sessions JOIN patients ON profile=patient_id").fetchall(),[("prev",)])
            with self.assertRaises(ValueError):
                patients.save(path,"A",None,0,{})
            patients.save(path,"A",key,1,{"Goal":"PrivateExample"})
            blob=db.execute("SELECT data FROM patients WHERE patient_id='A'").fetchone()[0]
            self.assertEqual(patients.unlock(key,"A",blob),{"Alias":"Legacy","Goal":"PrivateExample"})
            with self.assertRaises(ValueError):
                patients.save(path,"A",key,1,{"Goal":"Stale"})
            with self.assertRaises(InvalidTag):
                patients.save(path,"A",other,2,{"Goal":"Wrong"})
            for table in ("patient_assessments","rehab_plans"):
                for value in ("OldExample", "NewExample"):
                    patients.save(path,"A",key,2,{"sample":value},table)
                self.assertEqual([item["sample"] for _,item in patients.history(path,"A",key,table)],["NewExample","OldExample"])
                self.assertFalse(any("sample" in fields for _,fields in patients.history(path,"B",other,table)))
            db.close()
            self.assertNotIn(b"PrivateExample",path.read_bytes())
            self.assertNotIn(b"NewExample",path.read_bytes())


if __name__=="__main__":
    unittest.main()
