"""默认站点设置初始化。"""
from __future__ import annotations

from ...extensions import db
from ...models.setting import Setting


def init_default_settings() -> None:
    """初始化默认站点配置（不创建管理员）。"""
    for key, value in Setting.DEFAULTS.items():
        if not Setting.query.filter_by(key=key).first():
            db.session.add(Setting(key=key, value=str(value), description=key))
    # 标记为新装站点：v2.2/v2.3 升级兼容逻辑（create_app 中老站自动启用
    # 友情链接/自定义表单插件）仅对没有本标记的已初始化站点生效
    Setting.set('friend_link_plugin_migrated', '1')
    Setting.set('form_plugin_migrated', '1')
    db.session.commit()
