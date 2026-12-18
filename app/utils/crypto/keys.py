"""主密钥解析与国密子密钥派生（v3.3.5）。

主密钥沿用 ``ZHYCMS_ENC_KEY`` / ``instance/enc_key``，格式与此前一致；
SM4 / HMAC 子密钥由 SM3-KDF 从主密钥派生，进程内缓存，主密钥变更自然失效。
"""
from __future__ import annotations

import logging
import threading

from .digests import kdf_sm3

logger = logging.getLogger(__name__)

_LABEL_SM4 = b'zhycms:gm:sm4:v1'
_LABEL_MAC = b'zhycms:gm:mac:v1'

_cache: dict[tuple[bytes, bytes, int], bytes] = {}
_lock = threading.Lock()


def resolve_master_key() -> str:
    """优先取当前应用配置，无应用上下文时回退到 Config 类属性。"""
    try:
        from flask import current_app, has_app_context
        if has_app_context():
            key = current_app.config.get('ZHYCMS_ENC_KEY')
            if key:
                return key
    except (ImportError, RuntimeError) as e:
        logger.warning('从应用上下文读取加密密钥失败：%s', e)
    try:
        from ...config import Config
        return getattr(Config, 'ZHYCMS_ENC_KEY', '') or ''
    except ImportError as e:
        logger.warning('从 Config 读取加密密钥失败：%s', e)
        return ''


def _derive(key: str | bytes, label: bytes, length: int) -> bytes:
    raw = key.encode('utf-8') if isinstance(key, str) else bytes(key)
    cache_key = (raw, label, length)
    with _lock:
        cached = _cache.get(cache_key)
        if cached is not None:
            return cached
        derived = kdf_sm3(raw, label, length)
        _cache[cache_key] = derived
        return derived


def sm4_key(key: str | bytes) -> bytes:
    """派生 SM4 密钥（16 字节）。"""
    return _derive(key, _LABEL_SM4, 16)


def mac_key(key: str | bytes) -> bytes:
    """派生 HMAC-SM3 密钥（32 字节）。"""
    return _derive(key, _LABEL_MAC, 32)


def clear_cache() -> None:
    """清空子密钥缓存（测试或密钥轮换时使用）。"""
    with _lock:
        _cache.clear()
