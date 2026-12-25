"""当前 Windows 用户下的本地档案快捷码。仅用于分档，不替代多人登录。"""
import hashlib
import re
import secrets

from ._privacy import pack, unpack


def normalize(value):
    return re.sub(r"[\s-]", "", value).lower()


def looks_local(value):
    """单独的数字、编号及疑似输错的码都不得发送给问答模型。"""
    value = normalize(value)
    return bool(value.isdecimal() or re.fullmatch(r"[0-9a-f]{24,40}", value)
                or (re.fullmatch(r"[a-z0-9]{8,36}", value) and re.search(r"[0-9]", value)))


def contains_code(value):
    return bool(re.search(r"[0-9a-fA-F]{32}|(?<!\d)(?:\d[ -]?){9}\d(?!\d)", value))


def _digest(code):
    return hashlib.sha256(("neurogrip/recall/" + code).encode("ascii")).hexdigest()


def assign(db, ref):
    db.execute("""CREATE TABLE IF NOT EXISTS recall_links (
        patient_ref TEXT PRIMARY KEY NOT NULL REFERENCES patients ON DELETE CASCADE,
        digest TEXT UNIQUE NOT NULL,
        binding BLOB NOT NULL
    ) STRICT""")
    while True:
        code = f"{secrets.randbelow(10**10):010d}"
        digest = _digest(code)
        if not db.execute("SELECT 1 FROM recall_links WHERE digest=?", (digest,)).fetchone():
            break
    blob = pack(ref, f"{ref}/recall/{digest}")
    db.execute("""INSERT INTO recall_links VALUES (?,?,?)
                  ON CONFLICT(patient_ref) DO UPDATE SET digest=excluded.digest,binding=excluded.binding""",
               (ref, digest, blob))
    return code


def resolve(db, value):
    code = normalize(value)
    if re.fullmatch("[a-f0-9]{32}", code):
        if db.execute("SELECT 1 FROM patients WHERE patient_ref=?", (code,)).fetchone():
            return code
    if re.fullmatch("[0-9]{10}", code) and db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='recall_links'").fetchone():
        digest = _digest(code)
        row = db.execute("SELECT patient_ref,binding FROM recall_links WHERE digest=?", (digest,)).fetchone()
        if row:
            ref = row["patient_ref"]
            if unpack(row["binding"], f"{ref}/recall/{digest}") == ref:
                return ref
    raise KeyError("没有找到该档案")
