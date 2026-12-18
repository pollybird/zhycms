"""国密 Provider：SM4-CBC + HMAC-SM3 + PBKDF2-HMAC-SM3（v3.3.5）。

密文格式：``gm1:`` + URL-safe Base64(iv[16] ‖ ciphertext ‖ mac[32])，
采用 Encrypt-then-MAC，解密先校验 HMAC 再解 SM4。
"""
from __future__ import annotations

import base64
import hmac
import logging
import os
from typing import Any

from werkzeug.security import check_password_hash

from . import digests, keys
from .base import CryptoProvider
from .errors import DecryptionError

logger = logging.getLogger(__name__)

GM_PREFIX = 'gm1:'
PASSWORD_PREFIX = 'pbkdf2_sm3$'

# 纯 Python 不可用，密码哈希依赖 OpenSSL 原生 SM3；100000 次约 300ms
_KDF_ITERATIONS = 100000
_SALT_BYTES = 16
_IV_BYTES = 16
_MAC_BYTES = 32


def _sm4_module() -> Any:
    from gmssl import sm4
    return sm4


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode('ascii')


def _b64decode(text: str) -> bytes:
    padding = '=' * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


class GmProvider(CryptoProvider):
    name = 'gm'

    def __init__(self, key: str | None) -> None:
        self._key = key
        self._sm4_key = keys.sm4_key(key) if key else b''
        self._mac_key = keys.mac_key(key) if key else b''

    def is_available(self) -> bool:
        if not self._key or not self._sm4_key or not self._mac_key:
            return False
        if not digests.native_sm3_available():
            return False
        try:
            _sm4_module()
        except ImportError:
            return False
        return True

    def encrypt(self, plain: str) -> str:
        sm4 = _sm4_module()
        iv = os.urandom(_IV_BYTES)
        cipher = sm4.CryptSM4()
        cipher.set_key(self._sm4_key, sm4.SM4_ENCRYPT)
        ciphertext = cipher.crypt_cbc(iv, plain.encode('utf-8'))
        mac = digests.hmac_sm3(self._mac_key, iv + ciphertext)
        return GM_PREFIX + _b64encode(iv + ciphertext + mac)

    def decrypt(self, token: str) -> str:
        if not token.startswith(GM_PREFIX):
            raise DecryptionError('非国密密文')
        try:
            blob = _b64decode(token[len(GM_PREFIX):])
        except Exception as e:
            raise DecryptionError(f'国密密文解码失败：{e}') from e
        if len(blob) < _IV_BYTES + 16 + _MAC_BYTES:
            raise DecryptionError('国密密文长度非法')
        iv = blob[:_IV_BYTES]
        mac = blob[-_MAC_BYTES:]
        ciphertext = blob[_IV_BYTES:-_MAC_BYTES]
        if not hmac.compare_digest(mac, digests.hmac_sm3(self._mac_key, iv + ciphertext)):
            raise DecryptionError('国密密文完整性校验失败')
        sm4 = _sm4_module()
        cipher = sm4.CryptSM4()
        cipher.set_key(self._sm4_key, sm4.SM4_DECRYPT)
        try:
            return cipher.crypt_cbc(iv, ciphertext).decode('utf-8')
        except Exception as e:
            raise DecryptionError(f'SM4 解密失败：{e}') from e

    def digest(self, data: bytes | str) -> bytes:
        return digests.sm3_digest(data)

    def hmac_hex(self, key: bytes | str, msg: bytes | str) -> str:
        return digests.hmac_sm3_hex(key, msg)

    def password_hash(self, raw: str) -> str:
        salt = os.urandom(_SALT_BYTES)
        iterations = _KDF_ITERATIONS
        derived = digests.pbkdf2_sm3(raw.encode('utf-8'), salt, iterations)
        return f'{PASSWORD_PREFIX}{iterations}${_b64encode(salt)}${_b64encode(derived)}'

    def password_verify(self, stored: str | None, raw: str) -> bool:
        if not stored:
            return False
        if stored.startswith(PASSWORD_PREFIX):
            try:
                _, iterations_text, salt_text, hash_text = stored.split('$')
                iterations = int(iterations_text)
                salt = _b64decode(salt_text)
                expected = _b64decode(hash_text)
            except (ValueError, TypeError):
                return False
            if iterations <= 0 or not expected:
                return False
            actual = digests.pbkdf2_sm3(raw.encode('utf-8'), salt, iterations,
                                        len(expected))
            return hmac.compare_digest(actual, expected)
        # 兼容旧版 werkzeug scrypt 哈希（仅用于登录校验，成功后触发 rehash）
        return check_password_hash(stored, raw)

    def needs_rehash(self, stored: str | None) -> bool:
        if not stored or not stored.startswith(PASSWORD_PREFIX):
            return True
        try:
            iterations = int(stored.split('$')[1])
        except (IndexError, ValueError):
            return True
        return iterations < _KDF_ITERATIONS
