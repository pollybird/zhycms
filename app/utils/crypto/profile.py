"""加密配置（intl / gm）解析（v3.3.5）。

权威来源为 ``instance/crypto_profile.json``；环境变量
``ZHYCMS_CRYPTO_PROFILE`` 可覆盖（容器声明式配置）。文件不存在时默认
``intl``，保证存量安装零改动。
"""
from __future__ import annotations

import json
import logging
import os
import threading
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

PROFILE_INTL = 'intl'
PROFILE_GM = 'gm'
VALID_PROFILES = (PROFILE_INTL, PROFILE_GM)

ENV_VAR = 'ZHYCMS_CRYPTO_PROFILE'
FILE_ENV_VAR = 'ZHYCMS_CRYPTO_PROFILE_FILE'

_DEFAULT_VERSION = 1

_lock = threading.Lock()
_cache: dict[str, Any] = {'path': None, 'mtime': None, 'profile': None}
_env_warned = False


def profile_path() -> str:
    """加密配置文件路径（测试可通过 FILE_ENV_VAR 覆盖）。"""
    override = (os.environ.get(FILE_ENV_VAR) or '').strip()
    if override:
        return override
    from ...config import BASE_DIR
    return os.path.join(BASE_DIR, 'instance', 'crypto_profile.json')


def _normalize(name: Any) -> str | None:
    if isinstance(name, str):
        name = name.strip().lower()
    return name if name in VALID_PROFILES else None


def _read_file() -> str | None:
    path = profile_path()
    try:
        stat = os.stat(path)
    except OSError:
        return None
    if _cache['path'] == path and _cache['mtime'] == stat.st_mtime:
        return _cache['profile']
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        logger.warning('读取加密配置文件失败（回退 intl）：%s', e)
        return None
    name = _normalize((data or {}).get('profile'))
    if name is None:
        logger.warning('加密配置文件 profile 值非法（回退 intl）：%r',
                       (data or {}).get('profile'))
        return None
    _cache.update({'path': path, 'mtime': stat.st_mtime, 'profile': name})
    return name


def get_profile() -> str:
    """当前加密配置：环境变量 > 配置文件 > intl。"""
    global _env_warned
    env_name = _normalize(os.environ.get(ENV_VAR))
    if env_name:
        file_name = _read_file()
        if file_name and file_name != env_name and not _env_warned:
            _env_warned = True
            logger.warning('环境变量 %s=%s 与 %s=%s 不一致，以环境变量为准',
                           ENV_VAR, env_name, profile_path(), file_name)
        return env_name
    return _read_file() or PROFILE_INTL


def set_profile(name: Any) -> str:
    """原子写入加密配置（安装向导使用），返回规范化后的名称。"""
    normalized = _normalize(name)
    if normalized is None:
        raise ValueError(f'不支持的加密配置：{name!r}（可选 intl/gm）')
    path = profile_path()
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    payload = {
        'profile': normalized,
        'version': _DEFAULT_VERSION,
        'created_at': datetime.now(timezone.utc).isoformat(),
    }
    tmp_path = f'{path}.tmp'
    with _lock:
        with open(tmp_path, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, path)
        try:
            os.chmod(path, 0o600)
        except OSError as e:
            logger.warning('设置加密配置文件权限失败：%s', e)
        _cache.update({
            'path': path,
            'mtime': os.stat(path).st_mtime,
            'profile': normalized,
        })
    return normalized
