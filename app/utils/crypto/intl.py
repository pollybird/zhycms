"""国际算法 Provider：Fernet + SHA-256 + HMAC-SHA256（与 v3.3.4 等价）。"""
import hashlib
import hmac
import logging

from werkzeug.security import check_password_hash, generate_password_hash

from .base import CryptoProvider
from .errors import DecryptionError

logger = logging.getLogger(__name__)

_fernet = None
_fernet_key = None


def get_fernet(key):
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

    def __init__(self, key):
        self._key = key
        self._fernet = get_fernet(key)

    def is_available(self):
        return self._fernet is not None

    def encrypt(self, plain):
        return self._fernet.encrypt(plain.encode('utf-8')).decode('ascii')

    def decrypt(self, token):
        try:
            return self._fernet.decrypt(token.encode('ascii')).decode('utf-8')
        except Exception as e:
            raise DecryptionError(f'Fernet 解密失败：{e}') from e

    def digest(self, data):
        return hashlib.sha256(data).digest()

    def hmac_hex(self, key, msg):
        if isinstance(key, str):
            key = key.encode('utf-8')
        if isinstance(msg, str):
            msg = msg.encode('utf-8')
        return hmac.new(key, msg, hashlib.sha256).hexdigest()

    def password_hash(self, raw):
        return generate_password_hash(raw)

    def password_verify(self, stored, raw):
        if not stored:
            return False
        return check_password_hash(stored, raw)

    def needs_rehash(self, stored):
        return False
