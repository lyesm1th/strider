"""Windows DPAPI credential storage. No plaintext credentials in config, argv or logs."""
import ctypes
import json
import os
import tempfile
from pathlib import Path


def _transform(data: bytes, decrypt: bool) -> bytes:
    if os.name != 'nt':
        raise RuntimeError('Захищене сховище DPAPI доступне лише у Windows.')
    from ctypes import wintypes
    class DATA_BLOB(ctypes.Structure):
        _fields_ = [('cbData', wintypes.DWORD), ('pbData', ctypes.POINTER(ctypes.c_ubyte))]
    buf = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    src = DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)))
    dst = DATA_BLOB()
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    if decrypt:
        fn = crypt.CryptUnprotectData
        fn.argtypes = [ctypes.POINTER(DATA_BLOB), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DATA_BLOB)]
        fn.restype = wintypes.BOOL
        ok = fn(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(dst))
    else:
        fn = crypt.CryptProtectData
        fn.argtypes = [ctypes.POINTER(DATA_BLOB), wintypes.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DATA_BLOB)]
        fn.restype = wintypes.BOOL
        ok = fn(ctypes.byref(src), 'Strider R2', None, None, None, 1, ctypes.byref(dst))
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(dst.pbData, dst.cbData)
    finally:
        kernel.LocalFree(ctypes.cast(dst.pbData, ctypes.c_void_p))
        ctypes.memset(buf, 0, len(data))


def credential_path(root):
    return Path(root) / 'config' / 'r2.credentials.dpapi'


def save(root, access_key, secret_key):
    if not access_key or not secret_key:
        raise ValueError('Обидва ключі R2 обов’язкові.')
    raw = json.dumps({'access_key': access_key, 'secret_key': secret_key}).encode('utf-8')
    encrypted = _transform(raw, False)
    path = credential_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.r2-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(encrypted)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def load(root):
    path = credential_path(root)
    if not path.exists():
        return None
    values = json.loads(_transform(path.read_bytes(), True))
    return values['access_key'], values['secret_key']


def save_github(root, token):
    path=Path(root)/'config'/'github.credentials.dpapi'
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.gh-')
    try:
        with os.fdopen(fd,'wb') as f: f.write(_transform(token.encode(),False))
        os.replace(tmp,path)
    finally: Path(tmp).unlink(missing_ok=True)

def load_github(root):
    path=Path(root)/'config'/'github.credentials.dpapi'
    return _transform(path.read_bytes(),True).decode() if path.exists() else None
