"""国密 profile 下的会话 Cookie 签名摘要替换（v3.3.5）。

- 默认 Cookie Session：替换 ``SecureCookieSessionInterface.digest_method``；
- Flask-Session（Redis 服务端会话）：替换 ``_get_signer`` 使用 HMAC-SM3。

intl profile 下不做任何改动，Cookie 格式与 v3.3.4 完全一致。
"""
from __future__ import annotations

import logging
from typing import Any

from .digests import SM3Hash
from .profile import PROFILE_GM, get_profile

logger = logging.getLogger(__name__)


def apply_session_digest(app: Any) -> None:
    """按当前加密配置设置会话签名摘要（仅 gm 生效）。"""
    if get_profile() != PROFILE_GM:
        return
    try:
        interface = app.session_interface
        if hasattr(interface, '_get_signer'):  # Flask-Session
            from itsdangerous import Signer

            def _get_signer(_app: Any) -> Signer:
                return Signer(_app.secret_key, salt='flask-session',
                              key_derivation='hmac', digest_method=SM3Hash)

            interface._get_signer = _get_signer
        else:  # Flask 默认 Cookie Session
            interface.digest_method = staticmethod(SM3Hash)
    except Exception as e:
        logger.warning('国密会话签名启用失败（回退默认摘要）：%s', e)
