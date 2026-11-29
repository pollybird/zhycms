"""加密 Provider 抽象接口（v3.3.5）。"""
from abc import ABC, abstractmethod


class CryptoProvider(ABC):
    """国际算法（intl）与国密算法（gm）的统一接口。"""

    name = ''

    @abstractmethod
    def is_available(self):
        """依赖与密钥是否就绪。"""

    @abstractmethod
    def encrypt(self, plain):
        """加密明文字符串，返回密文。"""

    @abstractmethod
    def decrypt(self, token):
        """解密本 Provider 格式的密文，失败抛 DecryptionError。"""

    @abstractmethod
    def digest(self, data):
        """安全摘要原始字节。"""

    @abstractmethod
    def hmac_hex(self, key, msg):
        """HMAC 十六进制摘要。"""

    @abstractmethod
    def password_hash(self, raw):
        """生成密码哈希。"""

    @abstractmethod
    def password_verify(self, stored, raw):
        """校验密码（需兼容历史哈希）。"""

    @abstractmethod
    def needs_rehash(self, stored):
        """已有哈希是否需要按当前策略重算。"""
