"""Local patient records. Profile IDs refer to the existing training history."""
import hmac
from pathlib import Path
import json
import os
import sqlite3
from contextlib import closing
from uuid import uuid4

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def init(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS patients (
            patient_id TEXT PRIMARY KEY, salt BLOB NOT NULL, data BLOB NOT NULL,
            updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, revision INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS patient_assessments (
            id TEXT PRIMARY KEY, patient_id TEXT NOT NULL REFERENCES patients(patient_id),
            recorded TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, data BLOB NOT NULL
        );
        CREATE TABLE IF NOT EXISTS rehab_plans (
            id TEXT PRIMARY KEY, patient_id TEXT NOT NULL REFERENCES patients(patient_id),
            recorded TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, data BLOB NOT NULL
        );
        CREATE INDEX IF NOT EXISTS assessment_owner ON patient_assessments(patient_id,recorded);
        CREATE INDEX IF NOT EXISTS plan_owner ON rehab_plans(patient_id,recorded);
        """)


def local_key(path, salt, create=False):
    file=Path(path).with_suffix(".key")
    if create and not file.exists():
        with file.open("xb") as out:
            out.write(os.urandom(32))
    return hmac.digest(file.read_bytes(),salt,"sha256")


def seal(key, owner, fields):
    nonce=os.urandom(12)
    return nonce+AESGCM(key).encrypt(nonce,json.dumps(fields).encode(),owner.encode())


def unlock(key, owner, blob):
    return json.loads(AESGCM(key).decrypt(blob[:12],blob[12:],owner.encode()))


def save(path,pid,key,revision,fields,table="patients"):
    if table not in ("patients","patient_assessments","rehab_plans"):
        raise ValueError("Invalid section")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT data,revision FROM patients WHERE patient_id=?",(pid,)).fetchone()
        if not row and revision==0:
            salt=os.urandom(16)
            key=local_key(path,salt,create=True)
            initial=fields if table=="patients" else {}
            db.execute("INSERT INTO patients(patient_id,salt,data) VALUES (?,?,?)",
                       (pid,salt,seal(key,pid,initial)))
            if table=="patients":
                return
        elif not row or row[1]!=revision:
            raise ValueError("This record has changed. Reopen the patient record before saving.")
        else:
            previous=unlock(key,pid,row[0])
        if table=="patients":
            fields={**previous,**fields}
            db.execute("""UPDATE patients SET data=?,revision=revision+1,updated=CURRENT_TIMESTAMP
                          WHERE patient_id=?""",(seal(key,pid,fields),pid))
        else:
            rid=uuid4().hex
            blob=seal(key,pid+":"+table+":"+rid,fields)
            db.execute(f"INSERT INTO {table}(id,patient_id,data) VALUES (?,?,?)",(rid,pid,blob))


def history(path,pid,key,table,latest=False):
    if table not in ("patient_assessments","rehab_plans"):
        raise ValueError("Invalid section")
    with closing(sqlite3.connect(path)) as db:
        rows=db.execute(f"""SELECT id,datetime(recorded,'localtime'),data FROM {table}
                            WHERE patient_id=? ORDER BY recorded DESC,rowid DESC"""+(" LIMIT 1" if latest else ""),(pid,)).fetchall()
    return [(stamp,unlock(key,pid+":"+table+":"+rid,blob)) for rid,stamp,blob in rows]
