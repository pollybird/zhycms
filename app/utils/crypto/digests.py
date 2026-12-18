"""SM3 摘要工具（v3.3.5）。

优先使用 OpenSSL 原生 SM3（``hashlib.new('sm3')``），仅在运行环境不提供
SM3 时回退到纯 Python 的 ``gmssl``。纯 Python SM3 速度不足以支撑密码哈希，
因此国密 Provider 是否可用以原生 SM3 为准。
"""
from __future__ import annotations

import hashlib
import hmac as _hmac
from typing import Any, cast

try:
    hashlib.new('sm3', b'')
    _NATIVE_SM3 = True
except (ValueError, TypeError):  # pragma: no cover - 取决于 OpenSSL 构建
    _NATIVE_SM3 = False


def native_sm3_available() -> bool:
    """当前进程是否可用 OpenSSL 原生 SM3。"""
    return _NATIVE_SM3


def _gmssl_sm3(data: bytes) -> bytes:
    from gmssl import sm3 as gmssl_sm3
    from gmssl import func as gmssl_func
    return bytes.fromhex(gmssl_sm3.sm3_hash(gmssl_func.bytes_to_list(data)))


def sm3_digest(data: bytes | str) -> bytes:
    """返回 SM3 原始摘要（bytes）。"""
    if isinstance(data, str):
        data = data.encode('utf-8')
    if _NATIVE_SM3:
        return hashlib.new('sm3', data).digest()
    return _gmssl_sm3(data)


def sm3_hex(data: bytes | str) -> str:
    """返回 SM3 十六进制摘要。"""
    return sm3_digest(data).hex()


class SM3Hash:
    """hashlib 兼容的 SM3 摘要对象，供 itsdangerous/hmac 作为 digest_method。"""

    digest_size = 32
    block_size = 64
    name = 'sm3'

    def __init__(self, data: bytes = b'') -> None:
        self._data = bytes(data)

    def update(self, data: bytes) -> None:
        self._data += bytes(data)

    def digest(self) -> bytes:
        return sm3_digest(self._data)

    def hexdigest(self) -> str:
        return self.digest().hex()

    def copy(self) -> SM3Hash:
        return SM3Hash(self._data)

    def __copy__(self) -> SM3Hash:
        return self.copy()


def hmac_sm3(key: bytes | str, msg: bytes | str) -> bytes:
    """HMAC-SM3 原始摘要。"""
    if isinstance(key, str):
        key = key.encode('utf-8')
    if isinstance(msg, str):
        msg = msg.encode('utf-8')
    if _NATIVE_SM3:
        return _hmac.new(key, msg, 'sm3').digest()
    return _hmac.new(key, msg, cast(Any, SM3Hash)).digest()


def hmac_sm3_hex(key: bytes | str, msg: bytes | str) -> str:
    """HMAC-SM3 十六进制摘要。"""
    return hmac_sm3(key, msg).hex()


def _pbkdf2_fallback(password: bytes, salt: bytes, iterations: int,
                     dklen: int) -> bytes:
    """纯 Python PBKDF2-HMAC-SM3 兜底（仅保证功能可用）。"""
    h_len = 32
    blocks = (dklen + h_len - 1) // h_len
    out = b''
    for block_index in range(1, blocks + 1):
        u = hmac_sm3(password, salt + block_index.to_bytes(4, 'big'))
        acc = bytearray(u)
        for _ in range(iterations - 1):
            u = hmac_sm3(password, u)
            for i in range(h_len):
                acc[i] ^= u[i]
        out += bytes(acc)
    return out[:dklen]


def pbkdf2_sm3(password: bytes | str, salt: bytes | str, iterations: int,
               dklen: int = 32) -> bytes:
    """PBKDF2-HMAC-SM3 派生密钥。"""
    if isinstance(password, str):
        password = password.encode('utf-8')
    if isinstance(salt, str):
        salt = salt.encode('utf-8')
    iterations = int(iterations)
    if _NATIVE_SM3:
        return hashlib.pbkdf2_hmac('sm3', password, salt, iterations, dklen)
    return _pbkdf2_fallback(password, salt, iterations, dklen)


def kdf_sm3(secret: bytes | str, label: bytes | str, length: int) -> bytes:
    """基于 HMAC-SM3 的计数器模式 KDF。"""
    if isinstance(secret, str):
        secret = secret.encode('utf-8')
    if isinstance(label, str):
        label = label.encode('utf-8')
    out = b''
    counter = 1
    while len(out) < length:
        out += hmac_sm3(secret, label + counter.to_bytes(4, 'big'))
        counter += 1
    return out[:length]
