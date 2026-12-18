"""敏感配置加解密（v3.3.5 国密改造，原 v3.1.8 VULN-003）。

- profile=intl（默认）：Fernet + SHA-256，与 v3.3.4 完全一致；
- profile=gm：SM4-CBC + HMAC-SM3，密文前缀 ``gm1:``；
- 解密按密文前缀路由，支持双格式读取（升级 / 备份恢复安全）；
- 密钥不可用时优雅降级：加密返回原文、解密返回空串，并写一次 error 告警，
  不阻断业务。
"""
from __future__ import annotations

import hashlib
import hmac
import logging
from typing import Any

from . import digests, keys
from . import session as _session
from .base import CryptoProvider
from .errors import (CryptoError, CryptoUnavailableError, DecryptionError,
                     ProfileMismatchError)
from .gm import GM_PREFIX, GmProvider
from .intl import IntlProvider
from .intl import get_fernet as _get_fernet
from .profile import (ENV_VAR as PROFILE_ENV_VAR, PROFILE_GM, PROFILE_INTL,
                      VALID_PROFILES, get_profile, profile_path, set_profile)
from .session import apply_session_digest

logger = logging.getLogger(__name__)

# Fernet token 固定前缀（urlsafe base64 编码的版本字节 0x80 编码结果）
FERNET_PREFIX = 'gAAAAA'

_warned_unavailable = False


def _resolve_key() -> str:
    """优先取当前应用配置，无应用上下文时回退到 Config 类属性。"""
    return keys.resolve_master_key()


def current_profile() -> str:
    """当前加密配置（intl / gm）。"""
    return get_profile()


def get_provider(key: str | None = None, profile: str | None = None) -> CryptoProvider:
    """按配置返回 Provider；key 缺省时自动解析主密钥。"""
    key = _resolve_key() if key is None else key
    name = (profile or get_profile()).strip().lower()
    if name == PROFILE_GM:
        return GmProvider(key)
    return IntlProvider(key)


def _warn_unavailable_once(message: str) -> None:
    """密钥/依赖不可用告警：error 级，每进程仅记录一次（v3.1.10 VULN-025）。"""
    global _warned_unavailable
    if _warned_unavailable:
        return
    _warned_unavailable = True
    logger.error('%s（请配置环境变量 ZHYCMS_ENC_KEY 或检查 instance/enc_key）', message)


def _unavailable_message(profile: str) -> str:
    if profile == PROFILE_GM:
        return '国密加密不可用（缺少 gmssl 或 OpenSSL 未提供 SM3），敏感配置将以明文存储'
    return '加密密钥不可用，敏感配置将以明文存储'


def is_encryption_available() -> bool:
    """敏感配置加密是否可用（供启动检查与后台安全状态页展示）。"""
    return get_provider().is_available()


def is_encrypted(value: Any) -> bool:
    """判断值是否为已知格式的密文（国密或 Fernet）。"""
    if not value or not isinstance(value, str):
        return False
    return value.startswith(FERNET_PREFIX) or value.startswith(GM_PREFIX)


def encrypt_value(plain: Any) -> str:
    """加密敏感配置明文；密钥/依赖不可用时降级返回原文。"""
    if not plain:
        return plain
    profile = get_profile()
    provider = get_provider(profile=profile)
    if not provider.is_available():
        _warn_unavailable_once(_unavailable_message(profile))
        return plain
    try:
        return provider.encrypt(plain)
    except Exception as e:
        logger.error('敏感配置加密失败（降级明文存储）：%s', e)
        return plain


def decrypt_value(value: Any) -> str:
    """解密敏感配置密文；非密文原样返回。

    密钥不可用或解密失败（如密钥已轮换）时返回空串并告警，
    避免把密文当作明文泄露给业务层。
    """
    if not value or not isinstance(value, str):
        return value
    if value.startswith(GM_PREFIX):
        if get_profile() != PROFILE_GM:
            logger.error('检测到国密密文但当前加密配置非 gm，请检查 %s', profile_path())
        provider: CryptoProvider = GmProvider(_resolve_key())
        if not provider.is_available():
            _warn_unavailable_once('加密密钥不可用，无法解密敏感配置')
            return ''
        try:
            return provider.decrypt(value)
        except Exception as e:
            logger.warning('国密敏感配置解密失败：%s', e)
            return ''
    if value.startswith(FERNET_PREFIX):
        provider = IntlProvider(_resolve_key())
        if not provider.is_available():
            _warn_unavailable_once('加密密钥不可用，无法解密敏感配置')
            return ''
        try:
            return provider.decrypt(value)
        except Exception as e:
            logger.warning('敏感配置解密失败（密钥可能已轮换）：%s', e)
            return ''
    return value


def digest_bytes(data: bytes) -> bytes:
    """按当前配置计算安全摘要（intl=SHA-256，gm=SM3）。"""
    if get_profile() == PROFILE_GM:
        return digests.sm3_digest(data)
    return hashlib.sha256(data).digest()


def hmac_hex(key: bytes | str, msg: bytes | str) -> str:
    """按当前配置计算 HMAC 十六进制摘要（Webhook / JWT / 验证码）。"""
    if get_profile() == PROFILE_GM:
        return digests.hmac_sm3_hex(key, msg)
    if isinstance(key, str):
        key = key.encode('utf-8')
    if isinstance(msg, str):
        msg = msg.encode('utf-8')
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def hash_password(raw: str) -> str:
    """生成密码哈希（intl=werkzeug scrypt，gm=PBKDF2-HMAC-SM3）。"""
    return get_provider().password_hash(raw)


def verify_password(stored: str | None, raw: str) -> bool:
    """校验密码（gm 下兼容历史 werkzeug 哈希）。"""
    return get_provider().password_verify(stored, raw)


def needs_rehash(stored: str | None) -> bool:
    """已有密码哈希是否需要按当前策略重算。"""
    return get_provider().needs_rehash(stored)


__all__ = [
    'CryptoError', 'CryptoUnavailableError', 'DecryptionError',
    'ProfileMismatchError',
    'FERNET_PREFIX', 'GM_PREFIX', 'PROFILE_INTL', 'PROFILE_GM',
    'VALID_PROFILES', 'PROFILE_ENV_VAR',
    'apply_session_digest', 'current_profile', 'decrypt_value', 'digest_bytes',
    'encrypt_value', 'get_provider', 'hash_password', 'hmac_hex',
    'is_encrypted', 'is_encryption_available', 'needs_rehash', 'profile_path',
    'set_profile', 'verify_password',
]
