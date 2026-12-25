"""Windows 单机演示用昵称和 PIN。仅在用户同意建档或绑定时写入。"""
import hashlib
import hmac
import re
import secrets
import time
import unicodedata

from ._privacy import pack, unpack
from . import recall


class IdentityError(ValueError):
    pass


DENIED = "昵称或 PIN 不正确，或暂时无法登录。连续 5 次失败后请等 1 分钟。"
_ROUNDS = 600_000


def nickname(raw):
    name = " ".join(unicodedata.normalize("NFKC", raw).split())
    if (not 1 <= len(name) <= 24 or not any(c.isalpha() for c in name)
            or not all(c.isalnum() or c in " _-" for c in name)
            or re.fullmatch("[a-fA-F0-9]{32}", recall.normalize(name))):
        raise IdentityError("昵称需含汉字或字母，最多 24 个字符，可加数字、空格、下划线或短横线。")
    return name


def _index(name):
    return hashlib.sha256(("ng/nick/" + nickname(name).casefold()).encode()).hexdigest()


def is_code(raw):
    return bool(re.fullmatch("[0-9]{10}|[0-9a-f]{32}", recall.normalize(raw)))


def _exists(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='local_identity'").fetchone()


def linked(db, ref):
    return bool(_exists(db) and db.execute(
        "SELECT 1 FROM local_identity WHERE patient_ref=?", (ref,)).fetchone())


def check_name(db, name):
    key = _index(name)
    if _exists(db) and db.execute("SELECT 1 FROM local_identity WHERE lookup=?", (key,)).fetchone():
        raise IdentityError("该昵称在本机已使用。请选择其他昵称，或以老用户身份登录。")
    return key


def _derive(pin, salt):
    return hashlib.pbkdf2_hmac("sha256", pin.encode("ascii"), salt, _ROUNDS).hex()


def bind(db, ref, name, pin):
    if not re.fullmatch(r"[0-9]{6}", pin):
        raise IdentityError("请设置 6 位数字 PIN。")
    name = nickname(name)
    key = check_name(db, name)
    if linked(db, ref):
        raise IdentityError("该档案已经绑定昵称，请使用原昵称和 PIN 登录。")
    db.execute("""CREATE TABLE IF NOT EXISTS local_identity (
        patient_ref TEXT PRIMARY KEY NOT NULL REFERENCES patients ON DELETE CASCADE,
        lookup TEXT NOT NULL UNIQUE, protected BLOB NOT NULL,
        failures INTEGER NOT NULL DEFAULT 0, until_time REAL NOT NULL DEFAULT 0
    ) STRICT""")
    salt = secrets.token_bytes(16)
    data = dict(name=name, salt=salt.hex(), verifier=_derive(pin, salt))
    blob = pack(data, f"{ref}/nick/{key}")
    db.execute("INSERT INTO local_identity(patient_ref,lookup,protected) VALUES (?,?,?)", (ref,key,blob))


def verify(db, username, pin):
    """调用者在事务提交后处理失败，保留失败计数。"""
    row = None
    if _exists(db):
        if is_code(username):
            ref = recall.resolve(db, username)
            row = db.execute("SELECT * FROM local_identity WHERE patient_ref=?", (ref,)).fetchone()
        else:
            row = db.execute("SELECT * FROM local_identity WHERE lookup=?", (_index(username),)).fetchone()
    if not row or row["until_time"] > time.time():
        return None
    ref = row["patient_ref"]
    info = unpack(row["protected"], f"{ref}/nick/{row['lookup']}")
    if re.fullmatch(r"[0-9]{6}", pin) and hmac.compare_digest(
            _derive(pin, bytes.fromhex(info["salt"])), info["verifier"]):
        db.execute("UPDATE local_identity SET failures=0,until_time=0 WHERE patient_ref=?", (ref,))
        return ref, info["name"]
    count = row["failures"] + 1
    db.execute("UPDATE local_identity SET failures=?,until_time=? WHERE patient_ref=?",
               (0 if count >= 5 else count, time.time()+60 if count >= 5 else 0, ref))
    return None
