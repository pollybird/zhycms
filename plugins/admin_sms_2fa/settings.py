"""后台短信验证插件配置（全局键，所有站点共用一套）。

配置存于核心 Setting 键值表，统一 admin_sms_2fa_ 前缀；该前缀已在
app.models.setting.GLOBAL_KEY_PREFIXES 登记为全局键（恒读写 site_id=0）。
"""
from __future__ import annotations

from typing import Any

from app.models.setting import Setting

# 全部配置项及默认值（后台设置页按此清单渲染与保存）
DEFAULTS: dict[str, str] = {
    # 短信通道：log=开发模式（验证码写日志）/ aliyun=阿里云短信 / webhook=通用 HTTP 接口
    'admin_sms_2fa_provider': 'log',
    'admin_sms_2fa_aliyun_key_id': '',
    'admin_sms_2fa_aliyun_key_secret': '',
    'admin_sms_2fa_aliyun_sign': '',
    'admin_sms_2fa_aliyun_template': '',
    'admin_sms_2fa_webhook_url': '',        # 支持占位符 {phone} {code}
    'admin_sms_2fa_webhook_method': 'GET',  # GET / POST
    # 验证码策略
    'admin_sms_2fa_code_ttl': '300',        # 有效期（秒）
    'admin_sms_2fa_send_interval': '60',    # 同账号发送间隔（秒）
    'admin_sms_2fa_daily_limit': '10',      # 同账号每日发送上限
    'admin_sms_2fa_max_attempts': '5',      # 单条验证码连续失败上限
    # 未绑定手机号的管理员：skip=跳过二次验证 / deny=禁止登录
    'admin_sms_2fa_unbound_policy': 'skip',
}

ALL_KEYS: tuple[str, ...] = tuple(DEFAULTS)

# 数值型配置：(默认值, 最小值, 最大值)
INT_RANGES: dict[str, tuple[int, int, int]] = {
    'admin_sms_2fa_code_ttl': (300, 60, 1800),
    'admin_sms_2fa_send_interval': (60, 30, 600),
    'admin_sms_2fa_daily_limit': (10, 1, 50),
    'admin_sms_2fa_max_attempts': (5, 3, 10),
}

PROVIDERS = ('log', 'aliyun', 'webhook')
UNBOUND_POLICIES = ('skip', 'deny')

_MISSING = object()


def cfg(key: str) -> str:
    """读取单个配置（无记录时回退插件默认值）。

    核心 Setting.get 对未知键返回 ''，无法区分「无记录」与「显式置空」，
    故传入哨兵 default：行不存在才使用本插件 DEFAULTS；保存为空串时
    行已存在，应如实返回 ''。
    """
    val = Setting.get(key, default=_MISSING)
    if val is _MISSING:
        return DEFAULTS.get(key, '')
    return val


def int_cfg(key: str, default: int) -> int:
    """读取数值型配置，非法值回退默认值并按预设范围裁剪。"""
    lo, hi = 1, 10 ** 9
    if key in INT_RANGES:
        default, lo, hi = INT_RANGES[key]
    try:
        value = int(cfg(key))
    except (TypeError, ValueError):
        value = default
    return min(max(value, lo), hi)


def save(form_data: Any) -> list[str]:
    """保存设置页字段（仅白名单键），返回实际变更的键列表。

    webhook 地址在保存前做 SSRF 校验（占位符以 0 填充），不安全时抛
    ValueError 由路由层提示，不落库。
    """
    url_tpl = (form_data.get('admin_sms_2fa_webhook_url') or '').strip()
    if url_tpl:
        from app.utils.url_safety import assert_safe_external_url
        sample = url_tpl.replace('{phone}', '0').replace('{code}', '0')
        assert_safe_external_url(sample)

    values: dict[str, str] = {}

    provider = (form_data.get('admin_sms_2fa_provider') or 'log').strip()
    values['admin_sms_2fa_provider'] = provider if provider in PROVIDERS else 'log'

    for key in (
        'admin_sms_2fa_aliyun_key_id',
        'admin_sms_2fa_aliyun_key_secret',
        'admin_sms_2fa_aliyun_sign',
        'admin_sms_2fa_aliyun_template',
        'admin_sms_2fa_webhook_url',
    ):
        values[key] = (form_data.get(key) or '').strip()

    method = (form_data.get('admin_sms_2fa_webhook_method') or 'GET').strip().upper()
    values['admin_sms_2fa_webhook_method'] = 'POST' if method == 'POST' else 'GET'

    for key, (default, lo, hi) in INT_RANGES.items():
        try:
            num = int(form_data.get(key) or default)
        except (TypeError, ValueError):
            num = default
        values[key] = str(min(max(num, lo), hi))

    policy = (form_data.get('admin_sms_2fa_unbound_policy') or 'skip').strip()
    values['admin_sms_2fa_unbound_policy'] = policy if policy in UNBOUND_POLICIES else 'skip'

    changed: list[str] = []
    for key in ALL_KEYS:
        value = values[key]
        if Setting.get(key) != value:
            Setting.set(key, value)
            changed.append(key)
    return changed
