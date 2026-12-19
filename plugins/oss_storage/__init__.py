"""对象存储 OSS 插件（v2.4.0 官方内置）。

支持阿里云 OSS / 腾讯云 COS / 七牛云 Kodo 三家云端对象存储，与本地磁盘
存储一键切换。核心上传入口（app/utils/uploads.py）通过存储抽象层
（app/utils/storage.py）调用本插件注册的云驱动：

- 默认 local 本地驱动，插件启用但未配置时不产生任何云端调用；
- 云 SDK 为可选依赖（oss2 / cos-python-sdk-v5 / qiniu），懒加载；
- 插件禁用时存储驱动自动重置为本地，新上传不再走云端；
- 后台「对象存储」配置页：凭证配置、连接测试、本地文件一键迁移云端。

目录结构：
  manifest.json   元数据（builtin: true，min_core_version: 2.4.0）
  __init__.py      插件入口（PluginBase 子类）
  drivers/         三家云驱动（base.py 公共基类）
  admin.py         后台配置/测试/迁移路由（挂核心 admin_bp）
  migrate.py       本地 → 云端一键迁移（dry-run + 幂等执行）
  templates/oss_storage/settings.html  后台配置页
  translations/    插件独立翻译域（v2.3 国际化规范）
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, cast

from flask import Blueprint

from app.plugin_api import PluginBase

if TYPE_CHECKING:
    from .drivers.base import CloudStorageDriver

from . import admin as _admin  # noqa: F401  导入即注册后台路由

logger = logging.getLogger(__name__)


class OSSStoragePlugin(PluginBase):
    slug = 'oss_storage'
    version = '1.0.0'
    author = 'ZhyCMS 官方'

    permissions = [
        ('oss_storage:manage', '对象存储管理',
         '配置云存储凭证、切换存储驱动、本地文件迁移云端'),
    ]
    preset_role_grants: dict[str, list[str]] = {}

    @property
    def name(self) -> str:
        return self._('对象存储')

    @property
    def description(self) -> str:
        return self._(
            '阿里云 OSS / 腾讯云 COS / 七牛云 Kodo 云端对象存储支持，'
            '本地与云端一键切换，支持历史文件批量迁移云端；v2.4.0 内置插件'
        )

    @property
    def audit_modules(self) -> list[tuple[str, str]]:
        return [('oss_storage', self._('对象存储'))]

    def get_admin_menu(self) -> list[dict[str, str]]:
        return [{
            'label': self._('对象存储'),
            'endpoint': 'admin.oss_storage_index',
            'icon': 'fa-cloud-upload-alt',
            'permission': 'oss_storage:manage',
            'active_prefix': 'oss-storage',
        }]

    def get_admin_menu_icon(self) -> str:
        return 'fa-cloud-upload-alt'

    def get_frontend_blueprint(self) -> Blueprint:
        from flask import Blueprint
        # 无前台路由；注册蓝本仅为让插件模板进入 Jinja 搜索路径
        return Blueprint('oss_storage_frontend', __name__,
                         template_folder='templates')

    def get_storage_drivers(self) -> list[type[CloudStorageDriver]]:
        """自动发现 drivers/ 包下的全部云驱动（v2.6.2）。

        契约：drivers/ 下每个模块顶层定义的 CloudStorageDriver 子类
        （须有唯一非空 name 属性）都会被自动收集注册。新增云厂商时
        只需在 drivers/ 下新增一个驱动文件，无需改动本插件其它代码。
        以 ``_`` 开头的内部模块自动跳过。
        """
        import importlib
        import pkgutil
        from . import drivers as _pkg
        from .drivers.base import CloudStorageDriver

        found: dict[str, type[CloudStorageDriver]] = {}
        for _, modname, _ in pkgutil.iter_modules(_pkg.__path__):
            if modname.startswith('_'):
                continue
            try:
                mod = importlib.import_module(f'.{modname}', _pkg.__name__)
            except Exception as e:
                # 插件隔离：单个驱动文件导入失败不影响其它驱动
                logger.warning('对象存储驱动模块 %s 导入失败：%s', modname, e)
                continue
            for attr in vars(mod).values():
                if (isinstance(attr, type)
                        and issubclass(attr, CloudStorageDriver)
                        and attr is not CloudStorageDriver
                        and getattr(attr, 'name', cast(Any, ''))):
                    found[attr.name] = attr
        return [found[name] for name in sorted(found)]

    def on_disabled(self) -> None:
        """禁用插件：存储驱动强制回到本地，防止新上传指向不可用配置。"""
        try:
            from app.models.setting import Setting
            if Setting.get('storage_driver', 'local') != 'local':
                Setting.set('storage_driver', 'local')
        except Exception as e:
            # 插件隔离：重置存储驱动失败不影响禁用流程
            logger.warning('禁用对象存储插件时重置驱动失败：%s', e)


plugin = OSSStoragePlugin()
