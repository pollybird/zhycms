"""国际算法 Provider：Fernet + SHA-256 + HMAC-SHA256（与 v3.3.4 等价）。"""
from __future__ import annotations

import hashlib
import hmac
import logging
from typing import Any, cast

from werkzeug.security import check_password_hash, generate_password_hash

from .base import CryptoProvider
from .errors import DecryptionError

logger = logging.getLogger(__name__)

_fernet: Any = None
_fernet_key: str | bytes | None = None


def get_fernet(key: str | bytes | None) -> Any:
    """按密钥惰性构建并缓存 Fernet 实例（密钥变更时自动重建）。"""
    global _fernet, _fernet_key
    if not key:
        return None
    if _fernet is not None and _fernet_key == key:
        return _fernet
    try:
        from cryptography.fernet import Fernet
        instance = Fernet(key.encode('ascii') if isinstance(key, str) else key)
    except Exception as e:
        logger.warning('初始化加密组件失败：%s', e)
        return None
    _fernet = instance
    _fernet_key = key
    return instance


class IntlProvider(CryptoProvider):
    name = 'intl'

    def __init__(self, key: str | None) -> None:
        self._key = key
        self._fernet = get_fernet(key)

    def is_available(self) -> bool:
        return self._fernet is not None

    def encrypt(self, plain: str) -> str:
        return self._fernet.encrypt(plain.encode('utf-8')).decode('ascii')

    def decrypt(self, token: str) -> str:
        try:
            return self._fernet.decrypt(token.encode('ascii')).decode('utf-8')
        except Exception as e:
            raise DecryptionError(f'Fernet 解密失败：{e}') from e

    def digest(self, data: bytes | str) -> bytes:
        return hashlib.sha256(cast(bytes, data)).digest()

    def hmac_hex(self, key: bytes | str, msg: bytes | str) -> str:
        if isinstance(key, str):
            key = key.encode('utf-8')
        if isinstance(msg, str):
            msg = msg.encode('utf-8')
        return hmac.new(key, msg, hashlib.sha256).hexdigest()

    def password_hash(self, raw: str) -> str:
        return generate_password_hash(raw)

    def password_verify(self, stored: str | None, raw: str) -> bool:
        if not stored:
            return False
        return check_password_hash(stored, raw)

    def needs_rehash(self, stored: str | None) -> bool:
        return False
