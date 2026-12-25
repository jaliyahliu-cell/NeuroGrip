"""Windows 当前用户级 DPAPI。系统无法保护数据时直接报错，不降级到明文。"""
import ctypes as ct
from ctypes import wintypes as win
import json
import sys


class _Blob(ct.Structure):
    _fields_ = [("size", win.DWORD), ("data", ct.c_void_p)]


def _transform(data: bytes, context: bytes, *, decrypt: bool) -> bytes:
    if sys.platform != "win32":
        raise OSError("患者库仅支持 Windows 当前用户的 DPAPI。")
    crypt = ct.WinDLL("crypt32", use_last_error=True)
    local_free = ct.WinDLL("kernel32", use_last_error=True).LocalFree
    local_free.argtypes = [ct.c_void_p]
    local_free.restype = ct.c_void_p
    fn = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    pointer = ct.POINTER(_Blob)
    fn.argtypes = [pointer, ct.c_void_p, pointer, ct.c_void_p, ct.c_void_p, win.DWORD, pointer]
    fn.restype = win.BOOL
    src = ct.create_string_buffer(data)
    salt = ct.create_string_buffer(context)
    source = _Blob(len(data), ct.addressof(src))
    entropy = _Blob(len(context), ct.addressof(salt))
    result = _Blob()
    # CRYPTPROTECT_UI_FORBIDDEN，不使用计算机范围的共享密钥。
    if not fn(ct.byref(source), None, ct.byref(entropy), None, None, 1, ct.byref(result)):
        raise ct.WinError(ct.get_last_error())
    try:
        return ct.string_at(result.data, result.size)
    finally:
        ct.memset(result.data, 0, result.size)
        local_free(result.data)


def pack(value, context: str) -> bytes:
    plain = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
    return _transform(plain, context.encode("utf-8"), decrypt=False)


def unpack(blob: bytes, context: str):
    return json.loads(_transform(blob, context.encode("utf-8"), decrypt=True))
