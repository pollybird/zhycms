"""后台登录短信二次验证插件（v3.4.0 官方内置）。

目录结构：
  manifest.json                元数据（builtin: true）
  __init__.py                  Plugin 类定义与实例
  settings.py                  全局配置（Setting 表，admin_sms_2fa_ 前缀）
  models.py                    手机号绑定 + 验证码表（仅存 HMAC 哈希）
  sms.py                       验证码下发/校验与三种发送通道
  login.py                     登录挑战、验证码页、重发/取消路由
  admin.py                     后台配置与手机号绑定管理路由
  templates/admin/sms_2fa/     后台设置页与独立验证码页

工作方式：
  - 核心在密码校验通过后调用 ``admin_login_challenge(user)`` 钩子；
  - 命中账号已绑定手机号时，插件下发短信并跳转独立验证码页，
    验证通过后调用核心 ``finish_admin_login()`` 完成登录；
  - 未绑定手机号的账号按设置页策略「跳过验证」或「禁止登录」。
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from app.plugin_api import PluginBase

if TYPE_CHECKING:
    from flask import Blueprint

from . import admin as _admin  # noqa: F401  导入即注册后台路由
from . import login as _login  # noqa: F401  导入即注册登录二次验证路由


class AdminSms2FAPlugin(PluginBase):
    slug = 'admin_sms_2fa'
    version = '1.0.0'
    author = 'ZhyCMS 官方'

    permissions = [
        ('admin_sms_2fa:manage', '后台短信验证管理',
         '配置短信通道、验证码策略与管理员手机号绑定'),
    ]
    preset_role_grants: dict[str, list[str]] = {}

    @property
    def name(self) -> str:
        return self._('后台短信验证')

    @property
    def description(self) -> str:
        return self._(
            '后台登录二次验证：密码校验通过后向管理员绑定手机号发送短信验证码，'
            '验证通过方可进入后台'
        )

    @property
    def audit_modules(self) -> list[tuple[str, str]]:
        return [('admin_sms_2fa', self._('后台短信验证'))]

    def get_admin_menu(self) -> list[dict[str, str]]:
        return [{
            'label': self._('后台短信验证'),
            'endpoint': 'admin.admin_sms_2fa_index',
            'icon': 'fa-shield-alt',
            'permission': 'admin_sms_2fa:manage',
            'active_prefix': 'admin_sms_2fa',
        }]

    def get_admin_menu_icon(self) -> str:
        return 'fa-shield-alt'

    def get_frontend_blueprint(self) -> Blueprint:
        from flask import Blueprint
        # 无前台路由；注册蓝本仅为让插件模板进入 Jinja 分发加载器搜索路径
        return Blueprint('admin_sms_2fa_frontend', __name__,
                         template_folder='templates')

    def admin_login_challenge(self, user: Any) -> Any:
        """核心登录钩子：密码校验通过后决定是否需要短信二次验证。"""
        return _login.challenge_login(user)


plugin = AdminSms2FAPlugin()
