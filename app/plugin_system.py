"""插件系统运行时（v2.2.0）：发现、加载、注册、启停门控。

v2.6.4 新增：插件依赖（requires）、继承（extends）、最低核心版本
（min_core_version）校验。manifest.json 可声明：
  "requires": ["form", "oss_storage"]   启用前必须已启用的依赖插件
  "extends":  "form"                    基于该父插件二次开发，父插件须安装且启用
  "min_core_version": "2.6.3"           核心 CMS 版本不得低于此值
启用时强校验，不满足则拒绝启用并返回明确错误。


机制概要（详见 DESIGN-v2.2.0.md §2.3）：
  - 启动时全量导入 plugins/ 下所有插件并注册（蓝图/模板全局/菜单/API/sitemap 钩子），
    单个插件导入失败仅记录错误并在管理页标红，不拖垮启动；
  - 运行时以 site_settings.enabled_plugins（逗号分隔 slug）门控，
    启停只改设置值，即时生效、无需重启、天然兼容多 worker；
  - 启用动作幂等：种子权限点 → 预设角色补授权 → db.create_all() 兜底建表。

线程安全 / 多 worker 保证（v2.6.1）：
  - URL Map 仅在启动期（discover_and_load）被修改一次，运行时绝不增删路由，
    因此不存在运行时改 URL Map 的线程安全问题；
  - 启停操作只写 Setting 表（enabled_plugins），不触碰 URL Map；
  - plugin_enabled() 每次请求从 DB 读启用清单（请求级 memo via flask.g），
    多 worker 天然一致——worker A 启停后，worker B 下一次请求即读到新值；
  - 为降低 DB 读压力，启用清单额外经 Flask-Cache 缓存 60s；set_enabled_slugs()
    写入后主动 delete 缓存键。若缓存后端为 Redis，则跨 worker 自动失效；
    若为 SimpleCache，则仅本进程失效，最坏 60s 后自愈。
"""
from __future__ import annotations

import os
import json
import logging
import importlib
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any, cast

from flask import g, has_app_context

from .plugin_api import PluginBase  # noqa: F401  供类型提示与外部 import

if TYPE_CHECKING:
    from flask import Flask

logger = logging.getLogger(__name__)

# ============================================================
# 版本比较辅助
# ============================================================

def parse_version(version_str: str) -> tuple[int, ...]:
    """把版本字符串解析为整数元组，用于比较。

    '2.6.3' -> (2, 6, 3)，非数字段忽略，空串视为 (0,)。
    """
    if not version_str:
        return (0,)
    parts: list[int] = []
    for seg in str(version_str).split('.'):
        seg = seg.strip()
        if not seg:
            continue
        num = ''
        for ch in seg:
            if ch.isdigit():
                num += ch
            else:
                break
        parts.append(int(num) if num else 0)
    return tuple(parts) if parts else (0,)


def version_cmp(a: str, b: str) -> int:
    """比较两个版本字符串：a<b 返回 -1，a==b 返回 0，a>b 返回 1。

    缺位以 0 补齐（2.6 == 2.6.0）。
    """
    va = parse_version(a)
    vb = parse_version(b)
    n = max(len(va), len(vb))
    va += (0,) * (n - len(va))
    vb += (0,) * (n - len(vb))
    if va < vb:
        return -1
    if va > vb:
        return 1
    return 0


def current_core_version() -> str:
    """当前核心 CMS 版本号。"""
    try:
        from .models.setting import Setting
        return Setting.CMS_VERSION
    except Exception as e:
        logger.warning('读取核心版本号失败，按 0.0.0 处理：%s', e)
        return '0.0.0'


# 插件根目录（项目根 plugins/）
PLUGINS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'plugins'
)

SETTING_KEY = 'enabled_plugins'

# 启用清单缓存（v2.6.1）：经 Flask-Cache 缓存 60s 以降低 DB 读压力。
# 若缓存后端为 Redis，则 set_enabled_slugs() 的 delete 跨 worker 生效；
# 若为 SimpleCache，仅本进程失效，最坏 60s 后自愈。
_ENABLED_CACHE_KEY = 'plugin:enabled_slugs'
_ENABLED_CACHE_TTL = 60  # 秒


# ============================================================
# 插件记录与注册表
# ============================================================

class PluginRecord:
    """单个插件的运行期记录。"""

    def __init__(self, slug: str) -> None:
        self.slug = slug
        self.manifest: dict[str, Any] = {}  # manifest.json 内容
        self.instance: Any = None    # PluginBase 实例
        self.error: str | None = None  # 导入/注册失败原因
        self.module: Any = None

    @property
    def name(self) -> str:
        return (self.instance.name if self.instance else '') \
            or self.manifest.get('name', self.slug)

    @property
    def version(self) -> str:
        return (self.instance.version if self.instance else '') \
            or self.manifest.get('version', '')

    @property
    def description(self) -> str:
        return (self.instance.description if self.instance else '') \
            or self.manifest.get('description', '')

    @property
    def author(self) -> str:
        return (self.instance.author if self.instance else '') \
            or self.manifest.get('author', '')

    @property
    def min_core_version(self) -> str:
        return (getattr(self.instance, 'min_core_version', '') if self.instance else '') \
            or self.manifest.get('min_core_version', '')

    @property
    def requires(self) -> list[str]:
        """依赖插件 slug 列表（启用前必须已启用）。"""
        inst_requires = getattr(self.instance, 'requires', None) if self.instance else None
        if inst_requires:
            return list(inst_requires)
        raw = self.manifest.get('requires', [])
        if isinstance(raw, list):
            return [str(s) for s in raw]
        if isinstance(raw, str) and raw:
            return [raw]
        return []

    @property
    def extends(self) -> str:
        """父插件 slug（基于其二次开发，父插件须安装且启用）。"""
        inst_extends = getattr(self.instance, 'extends', '') if self.instance else ''
        return inst_extends or self.manifest.get('extends', '') or ''

    @property
    def loaded(self) -> bool:
        return self.instance is not None


_registry: list[PluginRecord] = []   # [PluginRecord]
_by_slug: dict[str, PluginRecord] = {}


def _record(slug: str) -> PluginRecord:
    rec = _by_slug.get(slug)
    if rec is None:
        rec = PluginRecord(slug)
        _by_slug[slug] = rec
        _registry.append(rec)
    return rec


# ============================================================
# 启用清单（site_settings.enabled_plugins）
# ============================================================

def enabled_slugs() -> set[str]:
    """读取当前启用插件 slug 集合（带 60s 缓存）。"""
    from .models.setting import Setting
    from .extensions import cache

    cached = cache.get(_ENABLED_CACHE_KEY)
    if cached is not None:
        return cached

    raw = Setting.get(SETTING_KEY, '') or ''
    slugs = {s.strip() for s in raw.split(',') if s.strip()}
    try:
        cache.set(_ENABLED_CACHE_KEY, slugs, timeout=_ENABLED_CACHE_TTL)
    except Exception as e:
        # 缓存失败不影响功能，下次请求重新读库
        logger.warning('插件启用清单写入缓存失败：%s', e)
    return slugs


def set_enabled_slugs(slugs: Iterable[str]) -> None:
    """写入启用清单（不去校验存在性，调用方负责）。"""
    from .models.setting import Setting
    from .extensions import db, cache

    Setting.set(SETTING_KEY, ','.join(sorted(set(slugs))))
    db.session.commit()
    # 清理请求级缓存
    if has_app_context():
        g.pop('_plugin_enabled_slugs', None)
    # 清理进程/共享缓存（Redis 后端时跨 worker 失效）
    try:
        cache.delete(_ENABLED_CACHE_KEY)
    except Exception as e:
        # 缓存删除失败最坏情况下 60s 后自愈
        logger.warning('插件启用清单缓存失效失败：%s', e)


def plugin_enabled(slug: str) -> bool:
    """插件启用守卫（请求级 memo）。"""
    if not has_app_context():
        return False
    try:
        slugs = g.get('_plugin_enabled_slugs')
        if slugs is None:
            slugs = enabled_slugs()
            g._plugin_enabled_slugs = slugs
        return slug in slugs
    except Exception as e:
        logger.warning('判断插件 %s 启用状态失败，按未启用处理：%s', slug, e)
        return False


# ============================================================
# 发现与加载
# ============================================================

def discover() -> None:
    """扫描 plugins/ 目录，读取 manifest（不导入代码）。"""
    if not os.path.isdir(PLUGINS_DIR):
        return
    for entry in sorted(os.listdir(PLUGINS_DIR)):
        pkg_dir = os.path.join(PLUGINS_DIR, entry)
        manifest_path = os.path.join(pkg_dir, 'manifest.json')
        if not os.path.isdir(pkg_dir) or not os.path.isfile(manifest_path):
            continue
        rec = _record(entry)
        try:
            with open(manifest_path, 'r', encoding='utf-8') as f:
                rec.manifest = json.load(f)
        except Exception as e:
            logger.warning('插件 %s 的 manifest.json 读取失败，按空元数据加载：%s',
                           entry, e)
            rec.manifest = {}


def _guarded_global(
        record: PluginRecord, fn: Callable[..., Any], fallback: Any) -> Callable[..., Any]:
    """把插件模板全局函数包上「插件启用」守卫：未启用返回安全空值，模板不崩。"""
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        if not plugin_enabled(record.slug):
            return fallback
        return fn(*args, **kwargs)
    wrapper.__name__ = getattr(fn, '__name__', 'plugin_global')
    wrapper.__doc__ = getattr(fn, '__doc__', '')
    return wrapper


def _register_instance(app: Flask, rec: PluginRecord) -> None:
    """把插件实例的各钩子注册到应用。"""
    from .admin import admin_bp  # 核心后台蓝本（此时还未 register_blueprint）

    inst = rec.instance

    # 0) v2.3.0 插件国际化：如插件提供 translations/ 目录，则登记 slug 的翻译域
    try:
        i18n_dir = inst.get_i18n_dir() if hasattr(inst, 'get_i18n_dir') else None
        if i18n_dir and os.path.isdir(i18n_dir):
            from .i18n import register_plugin_i18n
            register_plugin_i18n(rec.slug, i18n_dir, domain='messages')
    except Exception as e:
        # 插件隔离：单个插件 i18n 注册失败不拖垮整体
        app.logger.warning('插件 %s 国际化目录注册失败： %s', rec.slug, e)

    # 1) 后台路由（挂在核心 admin_bp 上，endpoint 自动获得前缀即时生效机制）
    inst.get_admin_routes(admin_bp)

    # 2) 前台蓝本（模板 + 静态资源）
    fbp = inst.get_frontend_blueprint()
    if fbp is not None:
        app.register_blueprint(fbp)

    # 3) 模板全局函数（包裹启用守卫）
    fallbacks = inst.get_jinja_fallbacks() or {}
    for name, fn in (inst.get_jinja_globals() or {}).items():
        app.jinja_env.globals[name] = _guarded_global(rec, fn, fallbacks.get(name))

    # 4) 内容 API 端点（api_bp 已先于插件注册到 app）
    try:
        from .api import api_bp
        inst.get_api_routes(api_bp)
    except ImportError:
        pass

    # 5) v2.4.0 存储驱动（oss_storage 插件注册云端 OSS 驱动）
    #    v2.6.2：驱动按归属插件门控——插件禁用后其驱动自动回退本地
    try:
        from .utils import storage as _storage
        for drv_cls in (inst.get_storage_drivers() or []):
            _storage.register_driver(drv_cls, owner_slug=rec.slug)
    except Exception as e:
        app.logger.warning('插件 %s 存储驱动注册失败： %s', rec.slug, e)

    # 6) v3.0.0 页面构建器组件（注册后按 owner=slug 做启用门控）
    try:
        from .builder.registry import register_widget
        for widget_cls in (inst.get_builder_widgets() or []):
            register_widget(widget_cls, owner=rec.slug)
    except Exception as e:
        app.logger.warning('插件 %s 构建器组件注册失败： %s', rec.slug, e)

    # 7) v3.0.0 页面构建器默认布局片段（builder/<scope>.json 自动发现）
    try:
        from .builder import contrib
        contrib.register_owner_layouts(rec.slug,
                                        inst.get_builder_layouts() or {})
    except Exception as e:
        from .builder import contrib
        contrib.register_owner_error(rec.slug, str(e))
        app.logger.warning('插件 %s 构建器布局片段登记失败： %s', rec.slug, e)


def _import_plugin_models_recursive(base_module: Any) -> None:
    """把插件包内的模型模块导入 metadata（仅用于 db.create_all()
    兜底建表，不做注册）。失败不影响启动，由 enable_plugin 再兜底。"""
    import pkgutil
    try:
        pkg_path = base_module.__path__
    except AttributeError:
        return
    for _finder, modname, ispkg in pkgutil.walk_packages(pkg_path, prefix=f'{base_module.__name__}.'):
        if ispkg or not modname.endswith('.models'):
            continue
        try:
            importlib.import_module(modname)
        except Exception as e:
            # 插件隔离：单个模型模块导入失败不阻断其他插件建表
            logger.warning('插件模型模块 %s 导入失败：%s', modname, e)


def discover_and_load(app: Flask, import_models_only: bool = False) -> None:
    """入口：扫描并导入全部插件，注册各钩子。在 create_app 中调用（须在
    register_blueprint(admin_bp) 之前、api 蓝本导入之后）。

    v2.4.0 兼容旧插件 db.create_all()：启动期 **先** 导入所有插件模型
    进入 ``db.metadata``，再 ``db.create_all()`` 建表；**之后** 才在
    ``enable_plugin()`` 再次执行 db.create_all() 幂等兜底；同时 Alembic
    迁移执行时也能看到插件模型表，避免 metadata 与 schema 不一致导致
    下一次 ``autogenerate`` 误报 DROP。

    :param import_models_only: 仅扫描并导入插件模型（建表/metadata 对齐
        用，不注册任何运行期钩子），用于启动期 pre-seed 场景。
    """
    discover()
    # 启动期校验 extends 父插件是否已安装（不要求启用，仅安装）。
    # 父插件缺失时标记错误，管理页标红，但不阻断其他插件加载。
    for rec in list(_registry):
        parent = rec.manifest.get('extends', '') if rec.manifest else ''
        if parent and parent not in _by_slug:
            rec.error = f'父插件 {parent} 未安装'
            app.logger.warning('插件 %s 的父插件 %s 未安装，已标记加载失败',
                               rec.slug, parent)
    for rec in list(_registry):
        if rec.error and not rec.loaded:
            continue
        if import_models_only:
            # 仅导入插件包（触发顶层 import）并递归导入 models 子模块
            try:
                module = importlib.import_module(f'plugins.{rec.slug}')
                rec.module = module
            except Exception as e:
                rec.error = f'{type(e).__name__}: {e}'
                app.logger.warning('插件 %s 预加载模型失败（不影响启动）： %s',
                                   rec.slug, e)
                continue
            _import_plugin_models_recursive(module)
            continue
        if rec.loaded:
            continue
        try:
            module = importlib.import_module(f'plugins.{rec.slug}')
            rec.module = module
            inst = getattr(module, 'plugin', None)
            if inst is None and hasattr(module, 'Plugin'):
                inst = module.Plugin()
            if not isinstance(inst, PluginBase):
                raise RuntimeError('插件缺少 plugin 实例（须为 PluginBase 子类）')
            rec.instance = inst
            _register_instance(app, rec)
        except Exception as e:  # 单插件失败不影响整体启动
            rec.error = f'{type(e).__name__}: {e}'
            import traceback
            app.logger.error('插件 %s 加载失败： %s\n%s',
                             rec.slug, e, traceback.format_exc())


# ============================================================
# 启停服务（插件管理页调用）
# ============================================================

def get_record(slug: str) -> PluginRecord | None:
    return _by_slug.get(slug)


def get_plugin_records() -> list[dict[str, Any]]:
    """插件管理页数据：[{slug,name,version,description,author,enabled,error,menu}]"""
    current = enabled_slugs()
    unadapted: set[str]
    try:
        from .utils.plugin_site_scope import unadapted_slugs
        unadapted = unadapted_slugs()
    except Exception as e:
        logger.warning('插件站群适配检查失败，适配标签按已适配展示：%s', e)
        unadapted = set()
    result: list[dict[str, Any]] = []
    for rec in _registry:
        menu: list[dict[str, Any]] = []
        if rec.instance is not None:
            try:
                menu = rec.instance.get_admin_menu() or []
            except Exception as e:
                # 插件隔离：菜单构建失败仅隐藏该插件菜单
                logger.warning('插件 %s 后台菜单构建失败：%s', rec.slug, e)
                menu = []
        result.append({
            'slug': rec.slug,
            'name': rec.name,
            'version': rec.version,
            'description': rec.description,
            'author': rec.author,
            'enabled': rec.slug in current,
            'error': rec.error,
            'loaded': rec.loaded,
            'builtin': bool(rec.manifest.get('builtin')),
            'menu': menu,
            'permissions': getattr(rec.instance, 'permissions', []) if rec.instance else [],
            'min_core_version': rec.min_core_version,
            'requires': rec.requires,
            'extends': rec.extends,
            'site_scope_adapted': rec.slug not in unadapted,
        })
    return result


def _seed_plugin_permissions(inst: PluginBase) -> None:
    """幂等种子权限点 + 预设角色补授权。"""
    from .extensions import db
    from .models.rbac import Permission, Role, RolePermission

    for code, label, desc in (inst.permissions or []):
        item = Permission.query.filter_by(code=code).first()
        if item is None:
            group = code.split(':', 1)[0] if ':' in code else ''
            db.session.add(Permission(code=code, name=label, description=desc, group=group))
    db.session.flush()

    for role_code, perm_codes in (inst.preset_role_grants or {}).items():
        role = Role.query.filter_by(code=role_code).first()
        if role is None:
            continue
        for pc in perm_codes:
            exists = RolePermission.query.filter_by(
                role_id=role.id, permission_code=pc).first()
            if exists is None:
                db.session.add(RolePermission(role_id=role.id, permission_code=pc))
    db.session.commit()


def validate_enable(slug: str) -> str | None:
    """启用前强校验：最低核心版本、依赖插件、父插件。

    返回错误信息字符串；全部通过返回 None。
    """
    rec = _by_slug.get(slug)
    if rec is None:
        return f'插件 {slug} 不存在'
    if not rec.loaded:
        return f'插件 {slug} 加载失败，无法启用：{rec.error or "未知原因"}'

    # 1) 最低核心版本
    min_ver = rec.min_core_version
    if min_ver:
        cur = current_core_version()
        if version_cmp(cur, min_ver) < 0:
            return (f'核心版本 {cur} 低于插件要求的最低版本 {min_ver}，'
                    f'请先升级 CMS')

    enabled = enabled_slugs()

    # 2) 依赖插件：requires 列表中每个插件必须已启用
    missing_deps = [d for d in rec.requires if d not in _by_slug]
    if missing_deps:
        return f'缺少依赖插件：{", ".join(missing_deps)}（请先安装）'
    unmet_deps = [d for d in rec.requires if d not in enabled]
    if unmet_deps:
        return f'请先启用依赖插件：{", ".join(unmet_deps)}'

    # 3) 父插件（extends）：必须安装且已启用
    parent = rec.extends
    if parent:
        if parent not in _by_slug:
            return f'父插件 {parent} 未安装，本插件基于其二次开发'
        if parent not in enabled:
            return f'请先启用父插件 {parent}，本插件基于其二次开发'

    # 4) 页面构建器布局片段（builder/<scope>.json）必须通过布局校验
    try:
        from .builder import contrib
        berr = contrib.validation_error(slug)
    except Exception as e:
        logger.warning('插件 %s 页面构建器布局片段校验失败：%s', slug, e)
        berr = str(e)
    if berr:
        return f'页面构建器布局片段不合法：{berr}'

    return None


def enable_plugin(slug: str) -> str | None:
    """启用插件：强校验 + 种子权限 + 兜底建表 + 写启用清单。返回错误信息或 None。"""
    err = validate_enable(slug)
    if err:
        return err
    rec = cast(PluginRecord, _by_slug.get(slug))
    try:
        from .extensions import db
        _seed_plugin_permissions(rec.instance)
        db.create_all()  # 插件模型已随导入进入 metadata，幂等
    except Exception as e:
        from .extensions import db
        db.session.rollback()
        return f'启用失败：{e}'
    slugs = enabled_slugs()
    slugs.add(slug)
    set_enabled_slugs(slugs)
    return None


def reverse_dependents(slug: str) -> list[str]:
    """返回当前已启用插件中，依赖或继承 ``slug`` 的插件 slug 列表。"""
    enabled = enabled_slugs()
    dependents: list[str] = []
    for rec in _registry:
        if rec.slug == slug or rec.slug not in enabled:
            continue
        if slug in rec.requires or rec.extends == slug:
            dependents.append(rec.slug)
    return dependents


def disable_plugin(slug: str) -> str | None:
    """禁用插件：仅移出启用清单（不删表、不清数据、不回收权限绑定）。

    若有其他已启用插件依赖或继承本插件，拒绝禁用并返回错误信息字符串；
    成功返回 None。禁用后调用插件 ``on_disabled()`` 回调（如 oss_storage
    会把存储驱动重置为本地，防止新上传指向已不可用的云端配置）；回调异常
    不影响禁用。
    """
    dependents = reverse_dependents(slug)
    if dependents:
        return (f'插件 {slug} 被以下已启用插件依赖，无法禁用：'
                f'{", ".join(dependents)}（请先禁用这些插件）')
    slugs = enabled_slugs()
    slugs.discard(slug)
    set_enabled_slugs(slugs)
    rec = _by_slug.get(slug)
    if rec is not None and rec.instance is not None:
        try:
            rec.instance.on_disabled()
        except Exception as e:
            # 插件隔离：禁用回调异常不影响禁用流程本身
            logger.warning('插件 %s 的 on_disabled 回调执行失败：%s', slug, e)
    return None


def remove_record(slug: str) -> bool:
    """卸载插件后从运行期注册表移除记录（列表/菜单/聚合钩子立即消失），
    并清理 sys.modules 缓存，便于同进程内重新上传同名插件。"""
    import sys
    # 清理页面构建器贡献（组件 + 默认布局片段）
    try:
        from .builder.registry import unregister_owner as _unreg_widgets
        _unreg_widgets(slug)
    except Exception as e:
        # 插件隔离：组件注销失败不影响卸载流程
        logger.warning('插件 %s 构建器组件注销失败：%s', slug, e)
    try:
        from .builder.contrib import unregister_owner as _unreg_layouts
        _unreg_layouts(slug)
    except Exception as e:
        # 插件隔离：布局片段注销失败不影响卸载流程
        logger.warning('插件 %s 构建器布局片段注销失败：%s', slug, e)
    rec = _by_slug.pop(slug, None)
    if rec is not None:
        try:
            _registry.remove(rec)
        except ValueError:
            pass
    prefix = f'plugins.{slug}'
    for key in [k for k in sys.modules
                if k == prefix or k.startswith(prefix + '.')]:
        sys.modules.pop(key, None)
    return rec is not None


# ============================================================
# 聚合钩子（菜单 / 审计模块 / sitemap / 演示数据）
# ============================================================

def admin_login_challenge(user: Any) -> Any:
    """聚合已启用插件的后台登录二次验证钩子（v3.4.0）。

    按注册顺序调用各插件的 ``admin_login_challenge(user)``，返回首个非 None
    的 Flask Response；没有任何插件拦截时返回 None。二次验证属于安全控制，
    钩子异常向上抛出（失败闭合），不得静默放行登录。
    """
    for rec in _registry:
        if rec.instance is None:
            continue
        try:
            if not plugin_enabled(rec.slug):
                continue
            resp = rec.instance.admin_login_challenge(user)
        except Exception:
            logger.exception('插件 %s 后台登录二次验证钩子执行失败', rec.slug)
            raise
        if resp is not None:
            return resp
    return None


def plugin_admin_menus() -> list[dict[str, Any]]:
    """后台侧边栏数据：启用插件（当前用户有权限的）的菜单项。
    返回 [{'slug','name','icon','items':[{'label','endpoint','permission','active_prefix'}]}]
    """
    from flask_login import current_user

    current = enabled_slugs()
    result: list[dict[str, Any]] = []
    for rec in _registry:
        if rec.slug not in current or rec.instance is None:
            continue
        try:
            items: list[dict[str, Any]] = rec.instance.get_admin_menu() or []
        except Exception as e:
            # 插件隔离：单个插件菜单异常时跳过
            logger.warning('插件 %s 后台菜单构建失败，已跳过：%s', rec.slug, e)
            items = []
        visible: list[dict[str, Any]] = []
        for item in items:
            perm = item.get('permission')
            if perm and not (getattr(current_user, 'is_super', False)
                             or (current_user.is_authenticated
                                 and current_user.has_permission(perm))):
                continue
            _label = item.get('label') or ''
            if isinstance(_label, str) and _label:
                # v2.3.0：插件菜单 label 走插件翻译域（插件没 translations/ 时 fallback 原文）
                try:
                    from .i18n import plugin_gettext
                    _label = plugin_gettext(rec.slug, _label)
                except Exception as e:
                    logger.warning('插件 %s 菜单标签翻译失败，使用原文：%s', rec.slug, e)
                try:
                    from flask_babel import gettext as _g
                    # 再查一次核心域（避免中文 label 实际来自 plugins/admin.py 视图变量）
                    # 只有插件翻译不命中（=原文）时再看核心，不重复翻译英文串
                    import re as _re
                    if _label and _re.search(r'[\u3400-\u9fff]', _label):
                        _core = _g(_label)
                        if _core and _core != _label:
                            _label = _core
                except Exception as e:
                    logger.warning('插件 %s 菜单标签核心域翻译失败，使用原文：%s',
                                   rec.slug, e)
            item = dict(item)
            item['label'] = _label
            visible.append(item)
        if visible:
            icon = (rec.instance.get_admin_menu_icon()
                    if hasattr(rec.instance, 'get_admin_menu_icon') else None) \
                or 'fa-plug'
            # v2.3.0：插件分组名（name）也翻译：先查插件翻译域，再回退核心域
            _name = rec.name
            if isinstance(_name, str) and _name:
                import re as _re2
                try:
                    from .i18n import plugin_gettext as _pg2
                    _name = _pg2(rec.slug, _name)
                except Exception as e:
                    logger.warning('插件 %s 分组名翻译失败，使用原文：%s', rec.slug, e)
                try:
                    from flask_babel import gettext as _g2
                    if _re2.search(r'[\u3400-\u9fff]', _name):
                        _c2 = _g2(_name)
                        if _c2 and _c2 != _name:
                            _name = _c2
                except Exception as e:
                    logger.warning('插件 %s 分组名核心域翻译失败，使用原文：%s',
                                   rec.slug, e)
            result.append({'slug': rec.slug, 'name': _name,
                           'icon': icon, 'items': visible})
    return result


def plugin_audit_modules() -> list[tuple[str, str]]:
    """审计页筛选下拉聚合：启用插件的 [(module_code, label)]。"""
    current = enabled_slugs()
    mods: list[tuple[str, str]] = []
    for rec in _registry:
        if rec.slug not in current or rec.instance is None:
            continue
        try:
            mods.extend(rec.instance.audit_modules or [])
        except Exception as e:
            # 插件隔离：审计模块声明异常时跳过该插件
            logger.warning('插件 %s 审计模块声明读取失败：%s', rec.slug, e)
    return mods


def plugin_frontend_menus() -> list[dict[str, str]]:
    """前台导航聚合（v2.2.0）：启用插件贡献的菜单项。
    返回 [{'label', 'url', 'target'}, ...]，单个插件异常静默跳过。
    """
    current = enabled_slugs()
    items: list[dict[str, str]] = []
    for rec in _registry:
        if rec.slug not in current or rec.instance is None:
            continue
        try:
            for m in (rec.instance.get_frontend_menu() or []):
                if not isinstance(m, dict):
                    continue
                label = (m.get('label') or '').strip()
                url = (m.get('url') or '').strip()
                if label and url:
                    items.append({
                        'label': label, 'url': url,
                        'target': (m.get('target') or '').strip(),
                    })
        except Exception as e:
            # 插件隔离：单个插件前台菜单异常时跳过
            logger.warning('插件 %s 前台菜单构建失败，已跳过：%s', rec.slug, e)
    return items


def frontend_guard() -> dict[str, Any] | None:
    """前台访问守卫聚合（v2.6.4）：返回第一个启用插件贡献的守卫 dict 或 None。

    守卫协议见 PluginBase.get_frontend_guard()。核心前台视图据此对
    member_only 栏目做导航过滤与访问拦截；无守卫时不做任何限制。
    """
    current = enabled_slugs()
    for rec in _registry:
        if rec.slug not in current or rec.instance is None:
            continue
        try:
            guard = rec.instance.get_frontend_guard()
        except Exception as e:
            # 插件隔离：守卫钩子异常时跳过该插件
            logger.warning('插件 %s 前台守卫钩子执行失败，已跳过：%s', rec.slug, e)
            continue
        if isinstance(guard, dict) and callable(guard.get('is_authenticated')):
            return guard
    return None


def collect_sitemap_urls(site_id: int | None = None) -> list[dict[str, Any]]:
    """sitemap.xml 聚合：启用插件贡献的 URL。

    v3.2.0 站群：插件钩子可选接收 `site_id` 关键字（未声明则按原签名调用），
    保证既有插件零改动兼容。
    """
    import inspect
    current = enabled_slugs()
    urls: list[dict[str, Any]] = []
    for rec in _registry:
        if rec.slug not in current or rec.instance is None:
            continue
        try:
            hook = rec.instance.get_sitemap_urls
            accepts_site = 'site_id' in inspect.signature(hook).parameters
            if site_id is not None and accepts_site:
                urls.extend(hook(site_id=site_id) or [])
            else:
                urls.extend(hook() or [])
        except Exception as e:
            # 插件隔离：sitemap 钩子异常时跳过该插件
            logger.warning('插件 %s sitemap URL 采集失败，已跳过：%s', rec.slug, e)
    return urls


def run_demo_data_hooks(industry: str) -> list[tuple[str, str]]:
    """演示数据生成：调用启用插件的 demo_data 钩子。返回 [(slug, error)]。"""
    current = enabled_slugs()
    errors: list[tuple[str, str]] = []
    for rec in _registry:
        if rec.slug not in current or rec.instance is None:
            continue
        try:
            rec.instance.generate_demo_data(industry)
        except Exception as e:
            errors.append((rec.slug, f'{type(e).__name__}: {e}'))
    return errors
