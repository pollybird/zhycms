"""加密模块异常类型。"""
from __future__ import annotations


class CryptoError(Exception):
    """加密模块基础异常。"""


class CryptoUnavailableError(CryptoError):
    """加密依赖或密钥不可用。"""


class DecryptionError(CryptoError):
    """密文损坏、密钥不匹配或完整性校验失败。"""


class ProfileMismatchError(CryptoError):
    """加密配置（intl/gm）与密文格式不匹配。"""
