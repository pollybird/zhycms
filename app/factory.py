"""应用工厂：配置 → 扩展 → 蓝图 → 启动步骤编排。"""
from __future__ import annotations

import logging
import os
import time
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse

from flask import abort, g, redirect, request, url_for
from flask.templating import _default_template_ctx_processor
from flask_login import current_user

if TYPE_CHECKING:
    from flask import Response

from .config import build_engine_options, config
from .core.admin_urls import (
    _patch_jinja_url_for,
    _register_dynamic_admin_rules,
    admin_url_for,
)
from .core.csp import _build_csp
from .core.flask_ext import _AdminPrefixAwareFlask, _TemplateRequestProxy
from .core.static_noise import register_static_fingerprint_noise
from .extensions import (
    babel,
    cache,
    db,
    jwt,
    limiter,
    login_manager,
    migrate,
    server_session,
)
from .i18n import _p, available_locales, current_locale, select_locale
from .startup.alembic import _alembic_bootstrap
from .startup.runtime import (
    _init_jwt_config,
    _maybe_rebuild_search_index,
    _resolve_redis_url,
)
from .startup.scheduler import _setup_scheduler

logger = logging.getLogger('app')


def _jinja_finalize(value: Any) -> Any:
    """v3.3.6：模板表达式求值为 ``None`` 时输出空串，而不是字面量 "None"。

    自定义主题常写 ``{{ seo.keywords or None }}`` 之类的兜底，Jinja 会把
    Python ``None`` 直接渲染成 "None"，最后写进 ``<meta content="None">``，
    既污染页面又影响 SEO。逐个模板去改不可持续，改在输出阶段统一归一。
    """
    return '' if value is None else value


def create_app(config_name: str | None = None) -> _AdminPrefixAwareFlask:
    if config_name is None:
        # ZHOCMS_ 为 v2.1 前旧前缀（历史拼写差异），保留兼容回退
        config_name = (os.environ.get('ZHYCMS_ENV')
                       or os.environ.get('ZHOCMS_ENV', 'default'))

    app = _AdminPrefixAwareFlask('app', instance_relative_config=False)

    # v3.1.8 VULN-001 纵深防御：渲染上下文中的 request 换为只读白名单代理，
    # 阻断 request.application.config / request['application'] 逃逸链
    def _secure_template_ctx() -> dict[str, Any]:
        rv = _default_template_ctx_processor()
        if 'request' in rv:
            rv['request'] = _TemplateRequestProxy(rv['request'])
        return rv

    app.template_context_processors[None] = [
        _secure_template_ctx
        if getattr(p, '__name__', '') == '_default_template_ctx_processor' else p
        for p in app.template_context_processors.get(None, [])
    ]
    app.config.from_object(config[config_name])

    # v3.4.1：反向代理真实 IP / 协议识别。安装动态中间件，生效层数在每次请求时
    # 按「后台安全设置 > 环境变量 ZHYCMS_TRUSTED_PROXY_COUNT > 0」解析；0 表示
    # 直连部署，完全不信任 X-Forwarded-* 头，避免客户端伪造 IP 绕过限流。
    from .core.proxy import apply_proxy_fix
    apply_proxy_fix(app)
    logger.info('反向代理头解析已就绪（后台安全设置优先；环境变量当前为 %s，0 表示不信任转发头）',
                app.config.get('ZHYCMS_TRUSTED_PROXY_COUNT'))

    # v3.1.9 VULN-012：生产环境禁止 DEBUG，避免 Werkzeug 调试器被暴露（可 RCE）。
    # 仅 production 硬阻断；default 映射 DevelopmentConfig，用于本地开发，
    # 一并阻断会导致 `python run.py` 无法启动，故只告警。
    if config_name == 'production' and app.config.get('DEBUG'):
        raise SystemExit(
            '生产环境禁止开启 DEBUG（ZHYCMS_ENV=production 时 DEBUG 必须为 False）')
    if config_name == 'default' and app.config.get('DEBUG'):
        app.logger.warning(
            '当前以开发配置运行（DEBUG=True），生产部署请设置 ZHYCMS_ENV=production')

    # v3.1.10 VULN-018：非 testing 环境误用 TestingConfig 固定密钥时拒绝启动，
    # 防止仓库内公开的测试密钥被带入生产（ZHYCMS_SECRET_KEY 环境变量优先）。
    # v3.3.7：扩展为完整的 SECRET_KEY 强度校验——长度 ≥32、不命中弱值、
    # 字符重复度不过高；环境变量显式配置的弱密钥直接拒绝启动，
    # instance/secret_key 中的存量弱值则重新生成并告警。
    from .core.secret_strength import enforce_secret_key
    enforce_secret_key(app, config_name)

    config[config_name].init_app(app)

    # v3.3.0 信创适配：方言注册与引擎参数必须早于 db.init_app（引擎创建）
    _final_db_uri = app.config.get('SQLALCHEMY_DATABASE_URI') or ''
    app.config['SQLALCHEMY_ENGINE_OPTIONS'] = build_engine_options(_final_db_uri)
    try:
        from sqlalchemy.engine import make_url
        _db_backend = make_url(_final_db_uri).get_backend_name()
    except Exception:
        _db_backend = ''
    app.config['ZHYCMS_DB_DIALECT'] = _db_backend
    if _db_backend == 'opengauss':
        from .utils.dialects import register_opengauss_dialect
        register_opengauss_dialect()
    elif _db_backend == 'kingbase':
        from .utils.dialects import register_kingbase_dialect
        register_kingbase_dialect()
    elif _db_backend == 'polardb_pg':
        from .utils.dialects import register_polardb_dialect
        register_polardb_dialect()
    elif _db_backend == 'dm':
        from .utils.dialects import register_dm_dialect
        if register_dm_dialect() != 'installed':
            raise RuntimeError(
                '缺少达梦 DM8 数据库驱动，请先安装 dmpython 与 dmSQLAlchemy'
                '（pip install -r requirements-dm.txt）')

    # 初始化扩展
    db.init_app(app)
    migrate.init_app(app, db, render_as_batch=True)
    login_manager.init_app(app)

    # v2.5.0：Redis 缓存 + 服务端 Session
    # 自动检测：环境变量 REDIS_URL 有值且 Redis 可达 → 启用；否则 SimpleCache + Cookie
    redis_url = _resolve_redis_url(app)
    # v3.2.10：限流与缓存/会话共用同一 Redis，多 worker 下计数才能共享
    from .services.runtime_guard import configure_redis_backends
    configure_redis_backends(app, redis_url)

    if redis_url:
        # Redis 缓存
        cache.init_app(app, config={
            'CACHE_TYPE': 'RedisCache',
            'CACHE_DEFAULT_TIMEOUT': app.config.get('CACHE_DEFAULT_TIMEOUT', 3600),
            'CACHE_REDIS_URL': redis_url,
            # v3.3.0：缓存键前缀必须与 Session 前缀（zhycms:sess:）不重叠。
            # cachelib 的 clear() 按前缀批量删除，旧前缀 `zhycms:` 会连带清空
            # Session，导致 Redis 模式下清缓存后用户被登出。
            'CACHE_KEY_PREFIX': app.config.get('CACHE_KEY_PREFIX', 'zhycms:cache:'),
            # v3.3.4：缓存客户端超时，避免 Redis 异常时 worker 无限等待到
            # gunicorn 超时被杀（表现为 nginx upstream prematurely closed）。
            'CACHE_OPTIONS': {
                'socket_connect_timeout': 3,
                'socket_timeout': 5,
                'retry_on_timeout': True,
            },
        })
        # 服务端 Session
        import redis as _redis
        app.config['SESSION_TYPE'] = 'redis'
        app.config['SESSION_PERMANENT'] = True
        app.config['SESSION_USE_SIGNER'] = True
        app.config['SESSION_KEY_PREFIX'] = 'zhycms:sess:'
        app.config['SESSION_REDIS'] = _redis.from_url(redis_url, decode_responses=False)
        server_session.init_app(app)
    else:
        # SimpleCache（单机零依赖）
        cache.init_app(app, config={
            'CACHE_TYPE': 'SimpleCache',
            'CACHE_DEFAULT_TIMEOUT': app.config.get('CACHE_DEFAULT_TIMEOUT', 3600),
            'CACHE_DIR': app.config.get('CACHE_DIR'),
        })

    # v3.3.5：国密 profile 下替换会话 Cookie 签名摘要（intl 不做任何改动）
    from .utils.crypto import apply_session_digest
    apply_session_digest(app)

    # v2.3.0 国际化：初始化 Babel 并注册 locale 选择器
    # （须在 db 之后：selector 内读 Setting；在蓝图注册之前）
    babel.init_app(app, locale_selector=select_locale)

    # v2.6.3：API JWT 鉴权初始化
    # v3.1.8 VULN-006：JWT 密钥与 SECRET_KEY 严格隔离，不再回退复用。
    # v3.2.1：密钥读取抽为 _init_jwt_config()，在 Alembic bootstrap 之后调用
    #（见下方 app_context 内），避免升级首启 settings 表结构未就绪时告警。
    jwt.init_app(app)

    # v3.1.9 VULN-007：JWT 服务端吊销。
    # 有 Redis 时启用 jti 黑名单（登出即时失效）；无 Redis 时降级为
    # “短期 access token 自然过期”模式，文档说明最长 15 分钟残留。
    if redis_url:
        import redis as _redis
        app.config['JWT_BLOCKLIST_REDIS'] = _redis.from_url(
            redis_url, decode_responses=True)
    else:
        app.config['JWT_BLOCKLIST_REDIS'] = None

    from .utils.jwt_blocklist import is_revoked as _jwt_is_revoked

    @jwt.token_in_blocklist_loader
    def _jwt_blocklist_check(
            _jwt_header: dict[str, Any], jwt_payload: dict[str, Any]) -> bool:
        return _jwt_is_revoked(jwt_payload.get('jti'))

    # v2.6.3：API 速率限制初始化
    # v3.2.10：配置 Redis 时使用共享存储，多 worker / 多实例计数一致
    limiter.init_app(app)

    # v3.2.10：运行形态自检（多 worker 无 Redis → ERROR + 后台横幅）
    from .services.runtime_guard import check_runtime
    check_runtime(app)

    # 兜底编译核心翻译（.mo 不入库；开发环境未 pybabel compile 时自动生成，
    # 避免英文等语种下全站 _() 文案回退中文）
    from .i18n import ensure_translations_compiled
    ensure_translations_compiled()

    # 注册用户加载器
    from .models.user import User

    @login_manager.user_loader
    def load_user(user_id: str) -> Any:
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

    # 登录视图名：需要兼容自定义前缀，login_manager.login_view 使用 endpoint，故保持默认即可
    login_manager.login_view = 'admin_auth.login'
    from flask_babel import lazy_gettext
    login_manager.login_message = lazy_gettext('请先登录后再访问该页面')
    login_manager.login_message_category = 'warning'

    # 注入全局模板变量
    @app.context_processor
    def inject_globals() -> dict[str, Any]:
        from .models.setting import Setting
        from .models.fragment import Fragment
        from .models.column import Column
        from .utils.themes import get_active_theme, resolve_ui_stack
        from .sites import current_site, current_site_id, accessible_sites
        from .utils.password_policy import get_password_policy, password_policy_hint

        settings = Setting.get_dict()
        fragments = Fragment.get_dict()
        nav_columns = Column.get_tree_cached(enabled_only=True)
        theme = get_active_theme()

        return dict(
            site_settings=settings,
            site_fragments=fragments,
            nav_columns=nav_columns,
            current_user=current_user,
            current_theme=theme,
            theme_base=f'themes/{theme}/base.html',
            # v3.4.0 M0：前台运行时栈（legacy / modern）；后台模板忽略此值，
            # 一律通过 ui_assets('admin') 取 modern 资产
            current_ui_stack=resolve_ui_stack(theme),
            # v3.2.4：后台密码复杂度策略（表单 minlength/提示随配置变化）
            password_policy=get_password_policy(),
            password_policy_hint=password_policy_hint,
            # v3.2.0 站群：当前站点与后台可切换站点列表
            current_site=current_site(),
            current_site_id=current_site_id(),
            admin_sites=accessible_sites(current_user) if current_user.is_authenticated else [],
            # CMS 自身标识（后台使用，与前台企业名称/版权严格区分，固定不可改）
            cms_name=Setting.CMS_NAME,
            cms_copyright=Setting.CMS_COPYRIGHT,
            cms_version=Setting.CMS_VERSION,
            # v3.1.10 VULN-025：加密不可用标记（后台 base.html 渲染红色横幅）
            zhycms_enc_unavailable=bool(app.config.get('ZHYCMS_ENC_UNAVAILABLE')),
            # v3.3.5：国密密文与加密配置不一致（后台 base.html 渲染红色横幅）
            zhycms_crypto_mismatch=bool(app.config.get('ZHYCMS_CRYPTO_PROFILE_MISMATCH')),
            # 迁移未完成标记（后台 base.html 渲染红色横幅，提示手动 flask db upgrade）
            zhycms_migration_failed=bool(app.config.get('ZHYCMS_MIGRATION_FAILED')),
            # v3.2.10：多 worker 未启用 Redis 时的运行形态告警
            zhycms_runtime_warning=app.config.get('ZHYCMS_RUNTIME_WARNING', ''),
        )

    # v2.2.0 插件菜单（启用 + 有权限才显示；后台模板使用）
    @app.context_processor
    def inject_plugin_menus() -> dict[str, Any]:
        try:
            from .plugin_system import plugin_admin_menus
            return dict(plugin_admin_menus=plugin_admin_menus())
        except Exception as e:
            # 插件隔离：菜单构建失败时后台使用核心菜单
            app.logger.warning('构建插件后台菜单失败，已跳过：%s', e)
            return dict(plugin_admin_menus=[])

    # v2.6.1：蓝图注册 + 插件加载 + 错误处理（抽离至 app/blueprints.py）
    from .blueprints import register_blueprints
    register_blueprints(app)

    # v3.3.6 安全：csrf.js 静态指纹降噪（精确路由覆盖默认静态分发）
    register_static_fingerprint_noise(app)

    # v3.2.0 站群：站点解析必须先于任何内容查询与模板渲染
    # （app 级 before_request 先于蓝图级执行，保证 check_site_status 拿到站点）
    from .sites import select_site
    app.before_request(select_site)
    # v3.2.1：站点关闭校验提升到 app 级，统一覆盖前台/API/插件前台蓝本
    from .frontend.views import check_site_status
    app.before_request(check_site_status)

    # 应用 url_for 动态前缀（模块5：路由修改即时生效）
    _patch_jinja_url_for(app)
    # 为当前 prefix 可能对应的老环境补充路由
    _register_dynamic_admin_rules(app)

    # 注册自定义过滤器
    from .utils.helpers import register_template_filters
    register_template_filters(app)

    # 把 admin_url_for 暴露给模板与 python 层
    app.jinja_env.globals['admin_url_for'] = admin_url_for
    # 模块8：前台列表分页 URL（伪静态 /{slug}-{N}.html 与动态 ?page=N 自动切换）
    from .frontend.views import frontend_pager_url
    app.jinja_env.globals['frontend_pager_url'] = frontend_pager_url

    # v2.3.0 国际化：注入切换器渲染函数与插件翻译 _p（_ 由 Flask-Babel 自动注入）
    app.jinja_env.globals['available_locales'] = available_locales
    app.jinja_env.globals['current_locale'] = current_locale
    app.jinja_env.globals['_p'] = _p

    # v2.5.0 内容级多语言：t(obj, field) 取翻译字段，无翻译 fallback 默认语言
    from .utils.i18n_content import t as i18n_t
    app.jinja_env.globals['t'] = i18n_t

    # v3.1.1 CSRF 同步 Token：模板中 {{ csrf_token() }} 生成/复用 Session Token
    from .utils.csrf import csrf_token
    app.jinja_env.globals['csrf_token'] = csrf_token

    # v3.4.0 M0：前端双栈资产出口（模板不再硬编码 vendor 版本路径）
    from .utils.ui_assets import asset_url, ui_assets
    app.jinja_env.globals['ui_assets'] = ui_assets
    app.jinja_env.globals['asset_url'] = asset_url

    # v3.3.6：模板输出兜底 —— 表达式结果为 None 时渲染空串（见 _jinja_finalize）
    app.jinja_env.finalize = _jinja_finalize

    # 初始化数据库表结构
    #
    # v2.4.0 兼容旧插件 db.create_all()：
    #   早期插件（banner/product/friend_link/form 等）在 v2.2/v2.3 时代通过
    #   enable_plugin() 调用 db.create_all() 建自己的模型表，启动期
    #   create_all 并没有把插件模型纳入 db.metadata。
    #   兼容策略：
    #     1) 先 discover_and_load(import_models_only=True)，把所有插件包的
    #        models.py 导入 db.metadata（仅导入模型，不做蓝图/路由注册）。
    #     2) 再 db.create_all()：核心表 + 插件模型表一次性补齐，Alembic
    #        bootstrap 之前 schema 已成型，不会出现「运行到一半某插件表
    #        不存在」的情况。
    #     3) 后续标准的 discover_and_load 注册蓝图、后台菜单等钩子——
    #        已导入的插件模块会被 Python import 缓存，不会重复导入。
    #     4) enable_plugin() 和 admin 初始化向导内的 db.create_all()
    #        仍保留作为二次兜底，对已经存在的表完全幂等。
    with app.app_context():
        from . import models  # noqa: F401  保证模型被导入
        from .plugin_system import discover_and_load
        discover_and_load(app, import_models_only=True)

        from sqlalchemy import inspect as _sqla_inspect
        _pre_has_users = _sqla_inspect(db.engine).has_table('users')

        db.create_all()

        try:
            _alembic_bootstrap(app, _pre_create_tables_exist=_pre_has_users)
        except Exception as e:
            # 迁移未完成会导致后续版本的结构/数据变更（含安全修复）全部缺失，
            # 不能按「非致命」静默跳过：记录 error 并在后台所有页面常驻告警。
            app.config['ZHYCMS_MIGRATION_FAILED'] = str(e) or 'unknown'
            app.logger.error(
                'Alembic 迁移未完成：%s。数据库结构可能落后于当前版本，'
                '请手动执行 `flask db upgrade` 后重启服务', e)

        # ===== v3.2.1：JWT 配置（迁移完成后读取，避免首启临时密钥告警）=====
        _init_jwt_config(app)

        # ===== v3.1.10 VULN-025 / v3.3.5：敏感配置加密可用性启动检查 =====
        # 密钥缺失时不拒绝启动（避免存量容器/多实例未配 ZHYCMS_ENC_KEY 升级后
        # 直接不可用），但标记 config 并记 error 日志，后台所有页面渲染红色横幅。
        try:
            from .utils.crypto import current_profile, is_encryption_available
            _crypto_profile = current_profile()
            if not is_encryption_available():
                app.config['ZHYCMS_ENC_UNAVAILABLE'] = True
                if _crypto_profile == 'gm':
                    app.logger.error(
                        '国密加密未启用（缺少 gmssl 或 OpenSSL 未提供 SM3），'
                        '敏感配置将以明文存储，请检查运行环境依赖')
                else:
                    app.logger.error(
                        '敏感配置加密未启用（ZHYCMS_ENC_KEY 未配置且 instance/enc_key '
                        '不可用），敏感配置将以明文存储，请尽快配置加密密钥')
            # v3.3.5：库内存在国密密文但配置非 gm，说明 crypto_profile.json 丢失
            if _crypto_profile != 'gm':
                from .models.setting import Setting as _Setting
                _has_gm = db.session.query(_Setting.id).filter(
                    _Setting.value.like('gm1:%')).first() is not None
                if _has_gm:
                    app.config['ZHYCMS_CRYPTO_PROFILE_MISMATCH'] = True
                    app.logger.error(
                        '检测到国密密文但当前加密配置为 %s，请恢复 '
                        'instance/crypto_profile.json 或设置 ZHYCMS_CRYPTO_PROFILE=gm',
                        _crypto_profile)
        except Exception as e:
            app.logger.warning('加密可用性检查失败（非致命）：%s', e)

        # ===== 幂等：初始化 RBAC 预设角色与权限 =====
        try:
            from .models.rbac import Role, Permission
            Permission.ensure_presets()
            Role.ensure_presets()
            # 默认站点（id=0）兜底：新装跳过增量迁移后不再由迁移 0012 创建，
            # 此处幂等补齐，避免新装缺失默认站点导致站点解析 / 外键校验异常。
            from .models.site import Site
            Site.ensure_default()
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            app.logger.warning('初始化 RBAC 预设角色/权限 / 默认站点失败：%s', e)

        # ===== 兼容旧 Article 数据：补 status 字段值 =====
        try:
            from .models.article import Article
            Article.ensure_status_column()
        except Exception as e:
            app.logger.warning('补全旧文章 status 字段失败：%s', e)

        # ===== v2.2 升级兼容：老站点一次性自动启用内置友情链接插件 =====
        # 新装站点在初始化向导中写入 friend_link_plugin_migrated 标记，
        # 只有缺失该标记的已初始化站点（v2.1 及以前升级）才自动启用一次；
        # 表名/审计模块代码与核心版一致，老数据与历史审计无缝保留。
        try:
            from .models.setting import Setting
            from .plugin_system import enable_plugin
            if (User.query.filter_by(is_deleted=False).first() is not None
                    and not Setting.get('friend_link_plugin_migrated')):
                enable_plugin('friend_link')
                Setting.set('friend_link_plugin_migrated', '1')
                db.session.commit()
        except Exception as e:
            db.session.rollback()
            app.logger.warning('自动启用友情链接插件迁移失败：%s', e)

        # ===== v2.3 升级兼容：老站点一次性自动启用内置表单插件 =====
        # 新装站点在初始化向导中写入 form_plugin_migrated 标记，避免误触发；
        # 仅已初始化站点（v2.2 及以前升级，缺本标记）才自动启用一次。
        # 表名/审计模块代码/后台路由路径/权限点与核心版完全一致，
        # 老站表单数据、提交记录与历史审计日志无缝保留。
        try:
            from .models.setting import Setting
            from .plugin_system import enable_plugin
            if (User.query.filter_by(is_deleted=False).first() is not None
                    and not Setting.get('form_plugin_migrated')):
                enable_plugin('form')
                Setting.set('form_plugin_migrated', '1')
                db.session.commit()
        except Exception as e:
            db.session.rollback()
            app.logger.warning('自动启用自定义表单插件迁移失败：%s', e)

        # ===== v2.4：oss_storage 对象存储插件一次性自动启用 =====
        # 启用后存储驱动仍为本地（storage_driver=local），不配置凭证不产生
        # 任何云端调用；仅为后台增加「对象存储」配置菜单。禁用插件会自动把
        # 存储驱动重置回本地。
        try:
            from .models.setting import Setting
            from .plugin_system import enable_plugin
            if (User.query.filter_by(is_deleted=False).first() is not None
                    and not Setting.get('oss_storage_plugin_seeded')):
                enable_plugin('oss_storage')
                Setting.set('oss_storage_plugin_seeded', '1')
                db.session.commit()
        except Exception as e:
            db.session.rollback()
            app.logger.warning('自动启用对象存储插件迁移失败：%s', e)

    # CSRF 纵深防御（v2.4.2）：对 Cookie 鉴权的状态变更请求做 Origin/Referer 同源校验。
    # SameSite=Lax 已挡住现代浏览器跨站 POST，此钩子额外覆盖旧浏览器（不识别 SameSite）
    # 与同站子域名场景。浏览器发起跨站 POST 时必然携带 Origin，攻击者无法伪造去除。
    @app.before_request
    def _csrf_same_origin_check() -> None:
        if request.method not in ('POST', 'PUT', 'PATCH', 'DELETE'):
            return
        # REST 内容 API 使用 X-API-Token 头鉴权（不依赖 Cookie），无 CSRF 风险，豁免
        if request.path.startswith('/api/'):
            return
        source = request.headers.get('Origin') or request.referrer
        # 非浏览器客户端（curl/SDK/脚本）无 Origin/Referer：放行，
        # 此类请求无法被跨站页面诱导发起，且已有 SameSite=Lax 兜底
        if not source:
            return
        source_host = (urlparse(source).netloc or '').lower()
        if source_host and source_host != (request.host or '').lower():
            abort(403, description='跨站请求被拒绝（CSRF origin check failed）')

    # CSRF 同步 Token（v3.1.1，GitCode issue #1 H2）：全站状态变更请求
    # 强制校验 Session 绑定 Token（表单 _csrf_token 字段或 X-CSRF-Token 头）。
    # /api/*（头鉴权无 CSRF 风险）与 /healthz 豁免；与上方同源校验互为纵深。
    from .utils.csrf import validate_csrf
    app.before_request(validate_csrf)

    # 未初始化拦截：后台与前台除初始化页外，都跳转
    @app.before_request
    def _check_initialized() -> Any:
        from sqlalchemy.exc import SQLAlchemyError

        # 允许访问静态资源、初始化路由与站点根文件（favicon/robots/sitemap）
        endpoint = request.endpoint or ''
        if endpoint in (
            'admin_auth.captcha', 'static', 'csrf_js_noise',
            'frontend.favicon', 'frontend.robots', 'frontend.sitemap',
            'frontend.captcha', 'frontend.healthz',
        ) or endpoint.startswith('setup.'):
            return

        try:
            initialized = User.query.filter_by(is_deleted=False).first() is not None
        except SQLAlchemyError:
            initialized = False

        if not initialized:
            return redirect(url_for('setup.index'))

    # 后台请求路径分发：兼容修改后即时生效（若启动时 prefix=A，用户改为 prefix=B，补充 B 前缀的所有 rule）
    @app.before_request
    def _dispatch_dynamic_admin_prefix() -> None:
        from .utils.admin_prefix import load_admin_prefix
        target = load_admin_prefix()
        path = request.path.rstrip('/') or '/'
        if path.startswith(f'/{target}') or path == f'/{target}':
            # 若当前 prefix 的规则已存在（注册时或上次补充过），直接放行由 WSGI router 匹配
            return
        # 新前缀未注册规则：在此一次性补上
        _register_dynamic_admin_rules(app, target_prefix=target)

    # v3.3.4：慢请求可观测性（配合保存链路分段日志定位超时）
    @app.before_request
    def _record_request_start() -> None:
        g._request_started = time.monotonic()

    @app.after_request
    def _log_slow_request(response: Response) -> Response:
        started = getattr(g, '_request_started', None)
        if started is not None:
            cost = time.monotonic() - started
            if cost >= 3:
                try:
                    user = (current_user.username
                            if current_user.is_authenticated else '-')
                except Exception:
                    user = '-'
                logger.warning('慢请求 %.2fs %s %s user=%s status=%s',
                               cost, request.method, request.path,
                               user, response.status_code)
        return response

    # 安全响应头基线（v2.4.1）：全站统一注入，防点击劫持/MIME 嗅探/外带 Referrer
    @app.after_request
    def _set_security_headers(response: Response) -> Response:
        response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
        response.headers.setdefault('X-Content-Type-Options', 'nosniff')
        response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
        # 简洁 CSP：默认同源；内联脚本/样式允许（AdminLTE/Jinja 渲染需要，
        # XSS 防护主要靠服务端转义）；图片允许 data: 与 https:（云存储/CDN）
        # v3.1.8 F-001：第三方源白名单由 _build_csp() 从 Setting 动态拼接
        response.headers.setdefault('Content-Security-Policy', _build_csp())
        # v3.1.2 M4（GitCode issue #2 兜底）：SVG 响应附加 sandbox CSP + 强制
        # image/svg+xml Content-Type，防止历史遗留 SVG 中嵌入脚本在浏览器执行
        # （即便上传校验已拒绝危险片段，对存量 SVG 也做兜底防护）。
        req_path = request.path.lower()
        if req_path.endswith('.svg'):
            response.headers['Content-Type'] = 'image/svg+xml; charset=utf-8'
            response.headers['X-Content-Type-Options'] = 'nosniff'
            response.headers['Content-Security-Policy'] = "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:"
        return response

    # 调度器初始化（模块4 自动备份 + 清理）
    with app.app_context():
        try:
            _setup_scheduler(app)
        except Exception:
            app.logger.exception('scheduler init failed (non-fatal)')
        # 进程重启后把长时间未更新的任务标记为失败，并清理半成品站点
        try:
            from .services.site_jobs import recover_stale_jobs
            recover_stale_jobs()
        except Exception as e:
            app.logger.warning('站点异步任务恢复检查失败（非致命）：%s', e)

    # v3.1.4：Tantivy 索引缺失时后台自动重建（升级无感，期间 SQL 兜底）
    with app.app_context():
        _maybe_rebuild_search_index(app)

    # 多站点部署时提示未适配站群作用域的插件（只告警，不阻止启动）
    with app.app_context():
        try:
            from .models.site import Site
            if len(Site.active_sites()) > 1:
                from .utils.plugin_site_scope import unadapted_slugs
                unadapted = unadapted_slugs()
                if unadapted:
                    app.logger.warning(
                        '多站点部署下存在未适配站群作用域的插件：%s',
                        '、'.join(sorted(unadapted)))
        except Exception as e:
            app.logger.warning('插件站群作用域检查失败（非致命）：%s', e)

    # 日志附加当前站点标签，便于多站部署时定位请求来源
    from .logging_ext import install_logging
    install_logging(app)

    return app
