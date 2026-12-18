"""存储抽象层（v2.4.0）：本地磁盘 / 云端对象存储统一接口。

核心上传唯一入口 ``app.utils.uploads.save_upload_file`` 通过本模块获取
"当前驱动"，不感知任何云厂商：

- 默认驱动 :class:`LocalStorageDriver`（文件保存在 ``app/static/uploads/``）；
- 云端驱动由官方内置插件 ``oss_storage`` 通过
  ``PluginBase.get_storage_drivers()`` 钩子注册（阿里云 OSS / 腾讯云 COS /
  七牛云 Kodo）；
- 插件禁用、驱动未注册或实例化异常时一律安全回退本地驱动；
- 云端上传失败抛显式异常（不静默回退本地，避免混合存储数据归属混乱）。

对象 key 约定：与本地相对路径一致，如 ``uploads/article/20260903/xxx.jpg``。
云端公开 URL = ``CDN 域名/对象 key``，域名统一做去尾斜杠标准化。
"""
from __future__ import annotations

import os
import logging

from flask import current_app, url_for

logger = logging.getLogger(__name__)


# ============================================================
# 异常体系：区分三类失败原因，便于定位与界面提示
# ============================================================

class StorageError(Exception):
    """存储层基础异常。"""


class StorageDependencyError(StorageError):
    """云厂商 SDK 未安装。"""


class StorageConfigError(StorageError):
    """凭证 / 桶等必填配置缺失。"""


class StorageUploadError(StorageError):
    """云端上传 / 删除 / 查询失败（携带原始错误）。"""


# ============================================================
# 驱动协议
# ============================================================

class StorageDriver:
    """存储驱动基类。云驱动由 oss_storage 插件实现并注册。"""

    #: 驱动标识（local / aliyun / tencent / qiniu）
    name = ''
    #: 上传后是否保留本地磁盘副本（本地驱动 True，云驱动 False）
    keeps_local_copy = True

    def save(self, local_path: str, key: str) -> str:
        """把本地文件发布到存储，返回可访问 URL。"""
        raise NotImplementedError

    def save_bytes(self, data: bytes, key: str) -> str:
        """把字节流发布到存储，返回可访问 URL。"""
        raise NotImplementedError

    def delete(self, key: str) -> None:
        """删除对象（不存在不报错）。"""
        raise NotImplementedError

    def exists(self, key: str) -> bool:
        """对象是否存在。"""
        raise NotImplementedError

    def public_url(self, key: str) -> str:
        """根据对象 key 生成公开访问 URL。"""
        raise NotImplementedError

    def health_check(self) -> tuple[bool, str]:
        """连通性 / 配置自检，返回 (ok: bool, message: str)。"""
        return True, 'ok'


class LocalStorageDriver(StorageDriver):
    """本地磁盘驱动（默认）：文件已在 UPLOAD_FOLDER 原位，save 为 no-op。"""

    name = 'local'
    keeps_local_copy = True

    def _abs_path(self, key: str) -> str:
        upload_root = current_app.config['UPLOAD_FOLDER']
        # key 形如 uploads/article/.../x.jpg；UPLOAD_FOLDER 指向 static/uploads
        rel = key
        if rel.startswith('uploads/'):
            rel = rel[len('uploads/'):]
        return os.path.join(upload_root, rel.replace('/', os.sep))

    def save(self, local_path: str, key: str) -> str:
        return self.public_url(key)

    def save_bytes(self, data: bytes, key: str) -> str:
        path = self._abs_path(key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as f:
            f.write(data)
        return self.public_url(key)

    def delete(self, key: str) -> None:
        try:
            path = self._abs_path(key)
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            pass

    def exists(self, key: str) -> bool:
        return os.path.exists(self._abs_path(key))

    def public_url(self, key: str) -> str:
        return url_for('static', filename=key)

    def health_check(self) -> tuple[bool, str]:
        upload_root = current_app.config['UPLOAD_FOLDER']
        if not os.path.isdir(upload_root):
            return False, f'上传目录不存在：{upload_root}'
        if not os.access(upload_root, os.W_OK):
            return False, f'上传目录不可写：{upload_root}'
        return True, '本地存储目录可写'


# ============================================================
# 驱动注册表（v2.6.2：驱动按「归属插件」门控）
# ============================================================

_DRIVERS: dict[str, type[StorageDriver]] = {'local': LocalStorageDriver}
#: 驱动名 → 注册它的插件 slug；None 表示核心/测试注册，不受插件启停门控
_DRIVER_OWNERS: dict[str, str | None] = {'local': None}


def register_driver(driver_cls: type[StorageDriver], owner_slug: str | None = None) -> None:
    """注册驱动类（插件启动时调用）。

    :param owner_slug: 注册方插件 slug。运行时该插件被禁用后，其驱动
        在 :func:`get_driver` 中自动回退本地。核心/测试注册传 None。
    """
    if not getattr(driver_cls, 'name', ''):
        raise ValueError('存储驱动必须定义 name 属性')
    _DRIVERS[driver_cls.name] = driver_cls
    _DRIVER_OWNERS[driver_cls.name] = owner_slug


def registered_drivers() -> list[str]:
    """返回已注册驱动名列表。"""
    return sorted(_DRIVERS.keys())


def _driver_allowed(name: str) -> bool:
    """驱动是否可用：归属插件未注册或已启用才可用（核心注册不受门控）。"""
    owner = _DRIVER_OWNERS.get(name)
    if owner is None:
        return True
    try:
        from ..plugin_system import plugin_enabled
        return plugin_enabled(owner)
    except Exception as e:
        logger.warning('判断存储驱动 %s 归属插件状态失败，按不可用处理：%s', name, e)
        return False


def get_driver(name: str | None = None) -> StorageDriver:
    """获取驱动实例。

    :param name: 驱动名；None 时读 Setting ``storage_driver``（默认 local）。
    :return: StorageDriver 实例。归属插件的驱动要求该插件已启用，
             否则安全回退 :class:`LocalStorageDriver`。
    """
    if name is None:
        try:
            from ..models.setting import Setting
            name = (Setting.get('storage_driver', 'local') or 'local').strip()
        except Exception as e:
            logger.warning('读取存储驱动配置失败，回退 local：%s', e)
            name = 'local'

    if name == 'local' or name not in _DRIVERS:
        return LocalStorageDriver()

    # 归属插件被禁用的驱动：安全回退本地
    if not _driver_allowed(name):
        return LocalStorageDriver()

    cls = _DRIVERS[name]
    return cls()


def active_driver_name() -> str:
    """当前实际生效的驱动名（考虑插件禁用 / 驱动缺失的回退）。"""
    try:
        return get_driver().name
    except Exception as e:
        logger.warning('查询当前存储驱动失败，回退 local：%s', e)
        return 'local'
