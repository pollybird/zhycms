import os
import re
import logging
import threading
import time
import uuid
from datetime import datetime
from urllib.parse import urlparse

from flask import Flask, redirect, url_for, request, g, abort
from flask_login import current_user
from flask.templating import (
    Environment as _FlaskTemplateEnvironment,
    _default_template_ctx_processor,
)
from jinja2.sandbox import SandboxedEnvironment

from .config import config, build_engine_options
from .extensions import db, login_manager, cache, set_scheduler, babel, migrate, server_session, jwt, limiter
from .i18n import select_locale, available_locales, current_locale, _p

logger = logging.getLogger(__name__)


# ============================================================
# 后台路由「即时生效」机制：动态替换 Jinja url_for 生成前缀
# ============================================================

class _SandboxedFlaskEnvironment(SandboxedEnvironment, _FlaskTemplateEnvironment):
    """全站 Jinja 沙箱环境（v3.1.8 VULN-001 加固）。

    多继承：SandboxedEnvironment 提供属性内省拦截（__class__/__mro__ 等
    dunder 访问抛 SecurityError，|attr 过滤器同样受检），Flask 模板环境
    保留 blueprint 模板路径解析。全站模板（前台主题/后台/插件）统一走沙箱，
    前台 render_template 链与构建器直渲链不再分裂。
    """

    def is_safe_attribute(self, obj, attr, value):
        # 放行模型的单下划线业务属性（栏目深度 _depth / 角色缓存 _roles，
        # 单下划线非 dunder，不构成属性内省链）；其余维持沙箱默认规则。
        if attr in ('_depth', '_roles'):
            return True
        return super().is_safe_attribute(obj, attr, value)


class _TemplateRequestProxy:
    """模板上下文中的 request 安全代理（v3.1.8 纵深防御）。

    只放行模板实际使用的只读属性白名单，阻断
    ``request.application.config['SECRET_KEY']`` / ``request['application']``
    等经由 request 对象逃逸到应用实例的攻击链（该链不经过 dunder，
    沙箱无法拦截，必须由代理收口）。
    """
    __slots__ = ('_request',)
    _ALLOWED = frozenset({
        'path', 'full_path', 'args', 'view_args', 'endpoint', 'method',
        'url', 'base_url', 'url_root', 'root_url', 'script_root', 'host',
        'host_url', 'referrer', 'blueprint', 'query_string', 'path_info',
    })

    def __init__(self, req):
        object.__setattr__(self, '_request', req)

    def __getattr__(self, name):
        if name in self._ALLOWED:
            return getattr(object.__getattribute__(self, '_request'), name)
        raise AttributeError(
            f'模板上下文中不允许访问 request.{name}（安全代理白名单外属性）')

    def __setattr__(self, name, value):
        raise AttributeError('模板 request 代理为只读')

    def __getitem__(self, key):
        # Jinja foo['bar'] 语义会回退 getattr，这里显式禁止下标形式绕过
        raise TypeError('模板 request 代理不支持下标访问')


class _AdminPrefixAwareFlask(Flask):
    """覆写 Flask 的 create_url_adapter 与 jinja_env 初始化，使 url_for('admin.*')
    自动使用 admin_config.json 中最新前缀，不必重启服务。"""

    # v3.1.8：全站模板沙箱化（前台主题 SSTI 修复的运行时层）
    jinja_environment = _SandboxedFlaskEnvironment

    def create_jinja_environment(self):
        env = super().create_jinja_environment()
        # Flask 默认把 config/request/session/g 放入 globals（供 import 的宏
        # 使用）。config 是 dict 子类，config.SECRET_KEY 经 getitem 回退可读，
        # request.application.config 链同理——globals 中剔除，渲染上下文中的
        # request 由 _TemplateRequestProxy 收口（见下方 context processor）。
        for key in ('config', 'request', 'session', 'g'):
            env.globals.pop(key, None)
        return env

    def create_url_adapter(self, request=None):
        adapter = super().create_url_adapter(request)
        return adapter

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._original_url_for = self.jinja_env.globals.get('url_for')
        # 等模型加载后再注入我们的包装 url_for
        self.before_first_request_funcs = []  # 避免新版弃用告警，使用 app_context_pushed


def _patch_jinja_url_for(app):
    """把 Jinja 全局的 url_for 对 admin / admin_auth endpoint 自动替换为最新前缀。"""
    from .utils.admin_prefix import load_admin_prefix

    original = app.jinja_env.globals.get('url_for') or url_for

    def patched_url_for(endpoint, **values):
        url = original(endpoint, **values)
        if endpoint and (endpoint.startswith('admin.') or endpoint.startswith('admin_auth.')):
            current_prefix = load_admin_prefix()
            # 匹配启动时注册的旧前缀，替换成当前配置中的前缀
            url = re.sub(r'^/(?:[a-zA-Z0-9_-]{2,32})/', f'/{current_prefix}/', url, count=1)
        return url

    # 只在第一次调用 url_for 时做前缀替换（懒替换）
    app.jinja_env.globals['url_for'] = patched_url_for

    # 同时 patch flask.url_for 在 Python 代码里的调用
    import flask as _flask
    _orig_build_url = _flask.url_for

    def python_url_for(endpoint, **values):
        url = _orig_build_url(endpoint, **values)
        if endpoint and (endpoint.startswith('admin.') or endpoint.startswith('admin_auth.')):
            current_prefix = load_admin_prefix()
            url = re.sub(r'^/(?:[a-zA-Z0-9_-]{2,32})/', f'/{current_prefix}/', url, count=1)
        return url

    # 不 patch 全局 flask.url_for（会影响其他 blueprint），而是提供工具函数 admin_url_for
    app.config['_patched_admin_url'] = True


def admin_url_for(endpoint, **values):
    """在 Python 视图代码中使用，生成带最新前缀的后台 URL。"""
    from flask import url_for as _url_for
    from .utils.admin_prefix import load_admin_prefix
    url = _url_for(endpoint, **values)
    if endpoint.startswith('admin.') or endpoint.startswith('admin_auth.'):
        current_prefix = load_admin_prefix()
        url = re.sub(r'^/(?:[a-zA-Z0-9_-]{2,32})/', f'/{current_prefix}/', url, count=1)
    return url


def _register_dynamic_admin_rules(app, target_prefix=None):
    """当后台 prefix 变更后：为新前缀补充 URL rule，并移除旧前缀 rule，使地址即时切换。

    规则：
    1. 找出「当前 url_map 下 admin.* / admin_auth.* 的 rule 所使用的前缀集合」；
       如果 target_prefix 已经存在，仍然会清理其他非 target 前缀。
    2. 把所有非 target_prefix 的 admin 规则移除，仅保留一个活动前缀；
       若目标前缀不是启动默认前缀，则新增目标前缀下的 rule（等价注册）。
    """
    from .utils.admin_prefix import load_admin_prefix, DEFAULT_PREFIX
    if target_prefix is None:
        target_prefix = load_admin_prefix()

    admin_rules = [
        r for r in list(app.url_map.iter_rules())
        if r.endpoint not in (None, 'static')
        and (r.endpoint.startswith('admin.') or r.endpoint.startswith('admin_auth.'))
    ]

    # 识别启动时（原始）前缀：取第一个合法目录段且为 admin rules 中最常见的目录段
    prefix_hist = {}
    for r in admin_rules:
        parts = r.rule.strip('/').split('/')
        if not parts:
            continue
        cand = parts[0]
        if cand and re.match(r'^[a-zA-Z0-9_-]{2,32}$', cand):
            prefix_hist[cand] = prefix_hist.get(cand, 0) + 1
    base_prefix = max(prefix_hist, key=prefix_hist.get) if prefix_hist else DEFAULT_PREFIX

    # 缓存基准前缀下的原始 rule：后续按 target_prefix 做等价重建时使用
    base_template_rules = [
        r for r in admin_rules
        if r.rule == f'/{base_prefix}' or r.rule.startswith(f'/{base_prefix}/')
    ]

    # 移除现有 prefix_hist 中**不等于 target_prefix** 的所有 admin rule（保证唯一性）
    active_prefixes = set(prefix_hist.keys())
    prefixes_to_remove = active_prefixes - {target_prefix}
    for r in list(admin_rules):
        parts = r.rule.strip('/').split('/')
        if not parts:
            continue
        head = parts[0]
        if head in prefixes_to_remove:
            try:
                app.url_map._rules.remove(r)
            except (ValueError, AttributeError):
                pass
            try:
                ep_rules = app.url_map._rules_by_endpoint.get(r.endpoint) or []
                if r in ep_rules:
                    ep_rules.remove(r)
            except (AttributeError, ValueError):
                pass
    # Werkzeug 3.x 的 StateMachineMatcher 会把 rule 编译为状态机，只靠 Map.update() 无法
    # 让 matcher 丢弃已删除 rule，必须显式重建 matcher。
    try:
        if hasattr(app.url_map, '_matcher'):
            merge_slashes = getattr(app.url_map, 'merge_slashes', True)
            if hasattr(app.url_map._matcher, 'add') and hasattr(app.url_map._matcher, 'update'):
                # 新建 matcher
                from werkzeug.routing.matcher import StateMachineMatcher
                app.url_map._matcher = StateMachineMatcher(merge_slashes=merge_slashes)
                for r in app.url_map._rules:
                    app.url_map._matcher.add(r)
    except Exception as e:
        app.logger.warning('重建 URL matcher 失败（后台前缀切换）：%s', e)
    # 标记 + 触发常规索引更新（_rules_by_endpoint 排序等）
    try:
        if hasattr(app.url_map, '_remap'):
            app.url_map._remap = True
        if hasattr(app.url_map, 'update'):
            app.url_map.update()
    except Exception as e:
        app.logger.warning('刷新 URL 路由索引失败（后台前缀切换）：%s', e)

    # 如果 target_prefix 就是基准前缀，无需 add（remove 已保留它）
    if target_prefix == base_prefix:
        return

    # 否则：基于缓存的基准前缀模板 rule(base_template_rules)，按 target_prefix 替换前缀后等价注册。
    # 注意：Flask 3 之后 app.add_url_rule 在处理首次请求后 AssertionError，
    # 因此直接用 Werkzeug Rule 构造后塞进 url_map._rules / _rules_by_endpoint，再统一 rebuild matcher。
    try:
        from werkzeug.routing import Rule as _WZRule
    except Exception as e:
        app.logger.warning('导入 Werkzeug Rule 失败，跳过动态后台前缀规则注册：%s', e)
        _WZRule = None

    new_rules_added = []
    existing_rules = {(rr.rule, frozenset(rr.methods or set()))
                      for rr in app.url_map.iter_rules()}
    for r in base_template_rules:
        if r.rule == f'/{base_prefix}':
            new_rule_path = f'/{target_prefix}'
        elif r.rule.startswith(f'/{base_prefix}/'):
            new_rule_path = f'/{target_prefix}' + r.rule[len(f'/{base_prefix}'):]
        else:
            continue
        methods = frozenset(r.methods or {'GET'})
        if (new_rule_path, methods) in existing_rules:
            continue

        try:
            if _WZRule is not None:
                # Werkzeug Rule 原生只接受少量参数（与 Flask App.add_url_rule 不同层）。
                # endpoint 已在构造时传入，且 url_map.add/append 会自动绑定。
                kwargs = {}
                if r.methods:
                    kwargs['methods'] = list(r.methods - {'HEAD', 'OPTIONS'})
                if r.defaults:
                    kwargs['defaults'] = dict(r.defaults)
                if r.strict_slashes is not None:
                    kwargs['strict_slashes'] = r.strict_slashes
                new_r = _WZRule(new_rule_path, endpoint=r.endpoint, **kwargs)
                # 必须先 bind 到 url_map，StateMachineMatcher 才会接受该 rule
                new_r.bind(app.url_map)
                app.url_map._rules.append(new_r)
                ep_list = app.url_map._rules_by_endpoint.setdefault(r.endpoint, [])
                ep_list.append(new_r)
                new_rules_added.append(new_r)
                existing_rules.add((new_rule_path, methods))
            else:
                app.add_url_rule(
                    new_rule_path,
                    endpoint=r.endpoint,
                    methods=list(r.methods - {'HEAD', 'OPTIONS'}) if r.methods else None,
                    defaults=r.defaults if hasattr(r, 'defaults') else None,
                    strict_slashes=r.strict_slashes,
                )
                existing_rules.add((new_rule_path, methods))
        except Exception as _e:
            app.logger.warning('register dynamic admin rule failed: %s endpoint=%s err=%s',
                               new_rule_path, r.endpoint, repr(_e))
            pass

    # 新增完毕后：重建 StateMachineMatcher + update 索引，保证新 rule 可匹配且可 url_for
    if new_rules_added:
        try:
            if hasattr(app.url_map, '_matcher'):
                merge_slashes = getattr(app.url_map, 'merge_slashes', True)
                if hasattr(app.url_map._matcher, 'add'):
                    from werkzeug.routing.matcher import StateMachineMatcher
                    app.url_map._matcher = StateMachineMatcher(merge_slashes=merge_slashes)
                    for _r in app.url_map._rules:
                        app.url_map._matcher.add(_r)
        except Exception as e:
            app.logger.warning('新增规则后重建 URL matcher 失败：%s', e)
        try:
            if hasattr(app.url_map, '_remap'):
                app.url_map._remap = True
            if hasattr(app.url_map, 'update'):
                app.url_map.update()
        except Exception as e:
            app.logger.warning('新增规则后刷新 URL 路由索引失败：%s', e)


# ============================================================
# 定时任务（模块4：自动备份 + 模块2：审计日志清理）
# ============================================================

def _acquire_scheduler_leadership(app):
    """多 worker 下通过 Redis 竞争调度器领导者，避免定时任务重复执行。"""
    token = f'{os.getpid()}:{uuid.uuid4().hex}'
    try:
        if cache.add('zhycms:sched:leader', token, timeout=90):
            return token
    except Exception as e:
        # 返回空字符串表示未取得锁但仍按无锁模式启动（Redis 异常时避免全部停摆）
        app.logger.warning('调度器领导者锁获取失败，按无锁模式运行：%s', e)
        return ''
    return None


def _start_leader_renewal(app, sched, token):
    """后台线程续期领导者锁；锁丢失时停止当前进程的调度器。"""
    def _loop():
        with app.app_context():
            while True:
                time.sleep(30)
                try:
                    if cache.get('zhycms:sched:leader') != token:
                        app.logger.warning('调度器领导者锁已丢失，停止本进程调度器')
                        sched.shutdown(wait=False)
                        from .services.runtime_guard import set_scheduler_role
                        set_scheduler_role('follower', app)
                        break
                    cache.set('zhycms:sched:leader', token, timeout=90)
                except Exception as e:
                    app.logger.warning('调度器领导者锁续期失败：%s', e)

    threading.Thread(target=_loop, daemon=True, name='zhycms-sched-leader').start()


def _setup_scheduler(app):
    """启动 APScheduler。

    多 worker + Redis 时仅领导者进程执行定时任务；可通过
    ``ZHYCMS_SCHEDULER_ENABLED=0`` 关闭内置调度，交由外部 cron。
    """
    try:
        from apscheduler.schedulers.background import BackgroundScheduler
        from apscheduler.triggers.cron import CronTrigger
        from apscheduler.triggers.interval import IntervalTrigger
    except ImportError:
        return None

    from .services.runtime_guard import (
        worker_count, redis_active, set_scheduler_role,
    )

    mode = (os.environ.get('ZHYCMS_SCHEDULER_ENABLED') or '').strip().lower()
    if mode in ('0', 'false', 'off', 'no'):
        set_scheduler_role('disabled', app)
        app.logger.info('内置调度器已通过 ZHYCMS_SCHEDULER_ENABLED 关闭')
        return None
    forced = mode in ('1', 'true', 'on', 'yes')

    leader_token = None
    if not forced and worker_count() > 1 and redis_active(app):
        leader_token = _acquire_scheduler_leadership(app)
        if leader_token is None:
            set_scheduler_role('follower', app)
            app.logger.info('当前 worker 未获得调度器领导者锁，跳过定时任务')
            return None

    sched = BackgroundScheduler(daemon=True, timezone='Asia/Shanghai')

    # 任务1：定时自动备份
    def scheduled_backup_job():
        with app.app_context():
            from .utils.backup_utils import run_scheduled_backup
            try:
                run_scheduled_backup()
            except Exception:
                app.logger.exception('scheduled backup failed')

    # 任务2：清理过期审计日志 + 过期备份 + 站点备份 + 到期回收站
    def cleanup_job():
        with app.app_context():
            from .models import AuditLog, BackupRecord, Setting
            try:
                keep = int(Setting.get('audit_log_keep_days', '90'))
                AuditLog.clean_expired(keep)
            except Exception:
                app.logger.exception('audit log cleanup failed')
            try:
                if Setting.get('backup_auto_clean') == 'on':
                    BackupRecord.cleanup_expired()
            except Exception:
                app.logger.exception('backup cleanup failed')
            try:
                from .services.site_backup import cleanup_expired_site_backups
                cleanup_expired_site_backups()
            except Exception:
                app.logger.exception('site backup cleanup failed')
            try:
                from .services.site_clone import purge_expired_recycle_bin
                purge_expired_recycle_bin()
            except Exception:
                app.logger.exception('site recycle bin cleanup failed')
            try:
                from .services.site_jobs import cleanup_old_jobs
                cleanup_old_jobs()
            except Exception:
                app.logger.exception('site job cleanup failed')

    # 每天 02:30 清理过期数据
    sched.add_job(cleanup_job, CronTrigger(hour=2, minute=30), id='zhycms_cleanup', replace_existing=True)

    # 任务3（v3.1.3 M8，GitCode issue #3）：浏览量缓存增量周期合并回 DB（~60s）。
    # 多 worker（gunicorn）不启动内置调度器时，由请求内阈值（200 次）兜底触发合并。
    def view_flush_job():
        with app.app_context():
            try:
                from .frontend.views import _flush_view_counts
                _flush_view_counts()
            except Exception:
                app.logger.exception('view count flush failed')

    sched.add_job(view_flush_job, IntervalTrigger(seconds=60), id='zhycms_view_flush', replace_existing=True)

    # 任务4：每天 00:30 写入站点资源指标快照（磁盘/文章/浏览量/缓存）
    def site_metrics_job():
        with app.app_context():
            try:
                from .services.site_metrics import snapshot_daily
                snapshot_daily()
            except Exception:
                app.logger.exception('site metrics snapshot failed')

    sched.add_job(site_metrics_job, CronTrigger(hour=0, minute=30),
                  id='zhycms_site_metrics', replace_existing=True)

    # 任务5：每天 08:00 巡检站点证书，剩余 10 天内到期时告警
    def ssl_expiry_job():
        with app.app_context():
            try:
                from .services.site_ssl import run_daily_check
                run_daily_check()
            except Exception:
                app.logger.exception('ssl expiry check failed')

    sched.add_job(ssl_expiry_job, CronTrigger(hour=8, minute=0),
                  id='zhycms_ssl_expiry', replace_existing=True)

    # 任务6（v3.2.12）：Webhook 到期事件投递（10s），多 worker 下仅领导者执行
    def webhook_delivery_job():
        with app.app_context():
            try:
                from .services.webhook import deliver_due_events
                deliver_due_events()
            except Exception:
                app.logger.exception('webhook delivery failed')

    sched.add_job(webhook_delivery_job, IntervalTrigger(seconds=10),
                  id='zhycms_webhook_delivery', replace_existing=True)

    # 备份任务在应用启动 + 每次设置保存时按配置 reschedule
    try:
        from .models import Setting
        mode = Setting.get('backup_schedule_mode', 'daily') or 'daily'
        time_str = Setting.get('backup_schedule_time', '03:00') or '03:00'
        hh, mm = 3, 0
        m = re.match(r'^(\d{1,2}):(\d{1,2})$', time_str)
        if m:
            hh, mm = int(m.group(1)), int(m.group(2))
        if Setting.get('backup_enable_scheduled') == 'on':
            if mode == 'weekly':
                trig = CronTrigger(day_of_week='mon', hour=hh, minute=mm)
            else:
                trig = CronTrigger(hour=hh, minute=mm)
            sched.add_job(scheduled_backup_job, trig, id='zhycms_backup', replace_existing=True)
    except Exception:
        app.logger.exception('scheduled backup setup failed')

    # 只在 Werkzeug 主进程启动（非 reloader 子进程）时启动，避免双进程重复执行
    if not os.environ.get('WERKZEUG_RUN_MAIN'):
        try:
            sched.start()
        except Exception as e:
            app.logger.warning('调度器启动失败（非致命，定时任务不可用）：%s', e)
            return None
        set_scheduler_role('leader', app)
        if leader_token:
            _start_leader_renewal(app, sched, leader_token)
    else:
        # reloader 父进程不启动调度器，也不参与领导者竞争
        set_scheduler_role('disabled', app)
    set_scheduler(sched)
    return sched


# ============================================================
# v2.4.0：Alembic 迁移 bootstrap
# ============================================================

def _dedupe_alembic_version(app):
    """清理 alembic_version 中的重复版本行。

    多 worker（gunicorn/uwsgi ≥2 进程）同时启动并执行迁移时，SQLite 的
    非事务 DDL 可能写入多条版本记录（如同时存在 0011 与 0001）。Alembic
    会因「当前版本互相重叠」拒绝 upgrade，Flask-Migrate 再 sys.exit(1)，
    表现为进程无提示退出。这里仅在记录能收敛到唯一链尾时清理旧记录。
    """
    from sqlalchemy import text

    rows = [r[0] for r in db.session.execute(
        text('SELECT version_num FROM alembic_version')).fetchall()]
    if len(rows) <= 1:
        return

    try:
        from alembic.script import ScriptDirectory
        from .config import BASE_DIR
        directory = os.path.join(BASE_DIR, 'migrations')
        cfg = app.extensions['migrate'].migrate.get_config(directory)
        script = ScriptDirectory.from_config(cfg)

        def _ancestors(rev_id):
            out, stack = set(), [rev_id]
            while stack:
                rev = script.get_revision(stack.pop())
                if rev is None:
                    continue
                downs = rev.down_revision
                downs = [downs] if isinstance(downs, str) else list(downs or [])
                for d in downs:
                    if d not in out:
                        out.add(d)
                        stack.append(d)
            return out

        tails = [r for r in rows
                 if all(r not in _ancestors(o) for o in rows if o != r)]
    except Exception as e:
        app.logger.warning('[Alembic] 版本表含多条记录 %s，无法解析迁移链，跳过自动修复：%s', rows, e)
        return

    if len(tails) != 1:
        # 真正的多分支（多 head）不擅自删除，交由人工处理
        app.logger.warning('[Alembic] 版本表含多条记录 %s（多分支），跳过自动修复', rows)
        return

    keep = tails[0]
    db.session.execute(
        text('DELETE FROM alembic_version WHERE version_num != :keep'), {'keep': keep})
    db.session.commit()
    app.logger.warning('[Alembic] 检测到 alembic_version 重复记录 %s，已清理并保留 %s', rows, keep)


def _alembic_bootstrap(app, _pre_create_tables_exist=None):
    """在 create_app 的 app_context 内调用。
    检测数据库状态，执行 stamp 或 upgrade：
    - 新装（db.create_all() 之前无核心表）：stamp 最新版本
    - 旧库（db.create_all() 之前已有核心表无 alembic_version）：stamp baseline → upgrade 增量
    - 已管理（有 alembic_version）：upgrade 增量

    ``_pre_create_tables_exist`` 由调用方在 ``db.create_all()`` 之前传入，
    用于区分「全新安装」与「旧库升级」——两者在 ``db.create_all()`` 之后
    都有核心表且无 ``alembic_version``，仅靠 post-create 检测无法区分。
    """
    from sqlalchemy import inspect as sqla_inspect
    from flask_migrate import upgrade as flask_upgrade, stamp as flask_stamp

    engine = db.engine
    insp = sqla_inspect(engine)

    has_alembic = insp.has_table('alembic_version')

    if has_alembic:
        _dedupe_alembic_version(app)

    is_new_install = _pre_create_tables_exist is False

    try:
        if is_new_install:
            flask_stamp(directory='migrations', revision='0021')
            app.logger.info('[Alembic] 新装 stamp 最新版本 0021')
        elif not has_alembic:
            flask_stamp(directory='migrations', revision='0001')
            app.logger.info('[Alembic] 旧库 stamp baseline 0001（v2.3.0 兼容）')
            flask_upgrade(directory='migrations')
            app.logger.info('[Alembic] 增量迁移完成')
        else:
            flask_upgrade(directory='migrations')
            app.logger.info('[Alembic] 增量迁移完成')
    except SystemExit as e:
        raise RuntimeError(f'Alembic 迁移失败（exit={e.code}），详见上方日志') from None


# ============================================================
# 主入口
# ============================================================

def _init_jwt_config(app):
    """v3.2.1：JWT 密钥/过期时间初始化。

    必须在 Alembic bootstrap 之后调用，避免升级首启时 `settings` 表尚无
    `site_id` 列导致读取失败而回退临时密钥（并产生误导性告警）。
    """
    try:
        import secrets as _secrets
        from .models.setting import Setting
        jwt_secret = Setting.get('jwt_secret_key')
        if not jwt_secret:
            jwt_secret = _secrets.token_urlsafe(32)
            try:
                Setting.set('jwt_secret_key', jwt_secret)
                db.session.commit()
                app.logger.warning(
                    'jwt_secret_key 未配置，已自动生成并持久化（加密存储）；'
                    '建议在后台「安全设置」中显式设置独立密钥')
            except Exception as e:
                db.session.rollback()
                app.logger.warning('jwt_secret_key 自动持久化失败，本次运行使用临时密钥：%s', e)
        app.config['JWT_SECRET_KEY'] = jwt_secret
        # 过期时间从 Setting 读取（分钟/天）
        try:
            app.config['JWT_ACCESS_TOKEN_EXPIRES'] = int(
                Setting.get('jwt_access_expires_minutes', '15')) * 60
        except (TypeError, ValueError):
            pass
        try:
            app.config['JWT_REFRESH_TOKEN_EXPIRES'] = int(
                Setting.get('jwt_refresh_expires_days', '7')) * 24 * 3600
        except (TypeError, ValueError):
            pass
    except Exception as e:
        # DB 不可用（如初始化向导阶段）：使用本次运行临时随机密钥，绝不回退 SECRET_KEY
        import secrets as _secrets
        app.logger.warning('读取 JWT 配置失败，本次运行使用临时随机密钥：%s', e)
        app.config['JWT_SECRET_KEY'] = _secrets.token_urlsafe(32)


def _resolve_redis_url(app):
    """v2.5.0：检测环境是否有可用的 Redis，返回 Redis URL 或 None。

    逻辑：环境变量 REDIS_URL 有值 → 尝试 ping，可达则启用，不可达则回退 SimpleCache。
    无环境变量 → None（SimpleCache + Cookie Session）。
    后台设置页仅展示此结果，不提供手动开关。
    """
    env_url = os.environ.get('REDIS_URL', '').strip()
    app.config['ZHYCMS_REDIS_FLAVOR'] = None
    app.config['ZHYCMS_REDIS_VERSION'] = None
    if not env_url:
        return None
    # 检测 Redis 是否可达
    try:
        import redis as _redis
        conn = _redis.from_url(env_url, decode_responses=False)
        conn.ping()
        # v3.3.0：识别 openAMDC / Redis；识别失败不影响启用与启动
        from .services.redis_backend import describe as _describe_redis
        meta = _describe_redis(conn)
        app.config['ZHYCMS_REDIS_FLAVOR'] = meta['flavor']
        app.config['ZHYCMS_REDIS_VERSION'] = meta['version']
        app.logger.info(
            '[Redis] 环境变量 REDIS_URL 已配置且 Redis 可达，启用 Redis 缓存'
            '（backend=%s version=%s）', meta['flavor'], meta['version'])
        return env_url
    except Exception as e:
        app.logger.warning(f'[Redis] REDIS_URL={env_url} 但连接失败（{e}），回退 SimpleCache')
        app.config['ZHYCMS_REDIS_FLAVOR'] = None
        app.config['ZHYCMS_REDIS_VERSION'] = None
        return None


def _maybe_rebuild_search_index(app):
    """v3.1.4：Tantivy 索引缺失时启动后台自动重建（升级无感）。

    v3.1.3→v3.1.4 升级后，Alembic 迁移已把 search_engine 改写为 tantivy 引擎，
    但磁盘上仍是旧 Whoosh 索引残壳。检测：引擎为 tantivy 且默认语言索引
    meta.json 缺失 → 后台线程 rebuild_all()；重建期间搜索走 SQL 兜底。
    原子占位文件保证多 worker 下仅一个进程执行；TESTING 环境跳过。
    """
    import threading
    if app.config.get('TESTING'):
        return
    try:
        from .constants import Search as _S
        from .models.setting import Setting
        if Setting.get('search_engine', _S.DEFAULT_ENGINE) != _S.ENGINE_TANTIVY:
            return
        from .utils.search import _get_index_root, rebuild_all, index_needs_rebuild
        root = _get_index_root()
        if not index_needs_rebuild():
            return  # 索引已存在且 schema 版本匹配，无需重建
        building = os.path.join(root, '.tantivy_building')
        try:
            fd = os.open(building, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
        except FileExistsError:
            return  # 其他 worker 正在重建
        app.logger.info('[Search] Tantivy 索引缺失，后台自动重建开始')

        def _bg():
            with app.app_context():
                try:
                    indexed, errors = rebuild_all()
                    app.logger.info(
                        '[Search] 后台自动重建完成：%d 篇索引，%d 个错误',
                        indexed, errors)
                except Exception:
                    app.logger.exception('[Search] 后台自动重建索引失败')
                finally:
                    try:
                        os.remove(building)
                    except OSError:
                        pass

        threading.Thread(target=_bg, daemon=True).start()
    except Exception:
        app.logger.exception('[Search] 索引自检异常（非致命）')


# v3.1.8 F-001：CSP 指令 → Setting 白名单键映射（值为换行分隔的 origin 列表）。
# 注意：frame-ancestors 不开放白名单（防点击劫持基线不可松动）；
# SVG 响应的 sandbox CSP 为安全兜底，永远不读取白名单。
_CSP_EXTRA_SOURCES = (
    ('script-src', 'security_csp_script_src'),
    ('style-src', 'security_csp_style_src'),
    ('img-src', 'security_csp_img_src'),
    ('font-src', 'security_csp_font_src'),
    ('connect-src', 'security_csp_connect_src'),
    ('media-src', 'security_csp_media_src'),
    ('frame-src', 'security_csp_frame_src'),
)

# 指令输出顺序：与 v3.1.7 基线逐字节一致，追加指令插在 frame-ancestors 之前
_CSP_DIRECTIVE_ORDER = (
    'default-src', 'script-src', 'style-src', 'img-src', 'font-src',
    'connect-src', 'media-src', 'frame-src', 'frame-ancestors',
)


def _build_csp():
    """构建 Content-Security-Policy 头（v3.1.8 F-001）。

    基础策略与 v3.1.7 完全一致；再从 Setting 读取 7 个指令的第三方源白名单
    （换行分隔 origin，保存时已校验格式）追加到对应指令。空白名单时输出与
    v3.1.7 基线逐字节一致（回归基线）。Setting 有请求级整表缓存，逐请求
    构建无额外 SQL；DB 不可用时降级为纯基础策略。
    """
    directives = {
        'default-src': ["'self'"],
        'script-src': ["'self'", "'unsafe-inline'"],
        'style-src': ["'self'", "'unsafe-inline'"],
        'img-src': ["'self'", 'data:', 'https:'],
        'font-src': ["'self'", 'data:'],
        'frame-ancestors': ["'self'"],
    }
    try:
        from .models.setting import Setting
        for directive, key in _CSP_EXTRA_SOURCES:
            raw = Setting.get(key) or ''
            extra = [line.strip() for line in raw.splitlines() if line.strip()]
            if extra:
                directives.setdefault(directive, []).extend(extra)
    except Exception as e:
        # DB 不可用（初始化向导等阶段）：降级为纯基础策略
        logger.warning('CSP 白名单读取失败，使用基础策略：%s', e)
    parts = []
    for name in _CSP_DIRECTIVE_ORDER:
        sources = directives.get(name)
        if sources:
            parts.append(name + ' ' + ' '.join(sources))
    return '; '.join(parts)


def create_app(config_name=None):
    if config_name is None:
        # ZHOCMS_ 为 v2.1 前旧前缀（历史拼写差异），保留兼容回退
        config_name = (os.environ.get('ZHYCMS_ENV')
                       or os.environ.get('ZHOCMS_ENV', 'default'))

    app = _AdminPrefixAwareFlask(__name__, instance_relative_config=False)

    # v3.1.8 VULN-001 纵深防御：渲染上下文中的 request 换为只读白名单代理，
    # 阻断 request.application.config / request['application'] 逃逸链
    def _secure_template_ctx():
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
    from .config import TESTING_SECRET_KEY_FALLBACK
    if config_name != 'testing' and app.config.get('SECRET_KEY') == TESTING_SECRET_KEY_FALLBACK:
        app.logger.error(
            '检测到非测试环境使用 TestingConfig 的固定 SECRET_KEY，'
            '请配置环境变量 ZHYCMS_SECRET_KEY，应用拒绝启动')
        raise SystemExit(
            'TestingConfig SECRET_KEY must not be used outside testing')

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
    def _jwt_blocklist_check(_jwt_header, jwt_payload):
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
    def load_user(user_id):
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
    def inject_globals():
        from .models.setting import Setting
        from .models.fragment import Fragment
        from .models.column import Column
        from .utils.themes import get_active_theme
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
    def inject_plugin_menus():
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
    def _csrf_same_origin_check():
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
    def _check_initialized():
        from sqlalchemy.exc import SQLAlchemyError

        # 允许访问静态资源、初始化路由与站点根文件（favicon/robots/sitemap）
        if request.endpoint in (
            'admin_auth.setup', 'admin_auth.captcha', 'static',
            'frontend.favicon', 'frontend.robots', 'frontend.sitemap',
            'frontend.captcha', 'frontend.healthz',
        ):
            return

        try:
            initialized = User.query.filter_by(is_deleted=False).first() is not None
        except SQLAlchemyError:
            initialized = False

        if not initialized:
            return redirect(url_for('admin_auth.setup'))

    # 后台请求路径分发：兼容修改后即时生效（若启动时 prefix=A，用户改为 prefix=B，补充 B 前缀的所有 rule）
    @app.before_request
    def _dispatch_dynamic_admin_prefix():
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
    def _record_request_start():
        g._request_started = time.monotonic()

    @app.after_request
    def _log_slow_request(response):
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
    def _set_security_headers(response):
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


__all__ = ['create_app', 'admin_url_for']
