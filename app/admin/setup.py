"""系统初始化向导（v3.3.5：4 步向导 + 连接测试 + 国密选择）。

从 ``app/admin/auth.py`` 迁出的初始化逻辑，改为服务端状态驱动的多步向导：

1. 环境检测
2. 数据库与缓存
3. 安全与管理员（含加密算法选择）
4. 演示数据与插件确认

向导状态保存在 ``instance/.setup_state.json``（权限 600，安装成功后删除），
避免把数据库密码/管理员密码写入客户端 Session Cookie。安装完成后写
``instance/.installed`` 标记，并跳转结果页。
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from collections.abc import Callable
from typing import Any, cast

from flask import (
    Blueprint, abort, current_app, flash, jsonify, redirect,
    render_template, request, url_for,
)
from werkzeug.wrappers import Response
from flask_babel import gettext as _gettext

from ..config import BASE_DIR
from ..extensions import db, limiter
from ..models.user import User
from ..utils.bootstrap import (
    create_admin, generate_demo_data, init_default_settings,
)
from ..utils.crypto import PROFILE_GM, PROFILE_INTL, current_profile, get_provider, set_profile
from ..utils.dbconfig import (
    DEFAULT_PORTS, build_uri, clear_db_config, save_db_config,
    switch_engine, test_connection,
)
from ..utils.password_policy import get_password_policy, password_policy_hint, validate_password

setup_bp = Blueprint('setup', __name__, template_folder='templates')

SETUP_PLUGINS = ('banner', 'product', 'friend_link', 'form')
VISIBLE_PLUGINS = ('banner', 'product', 'friend_link')
DEMO_TYPES = ('none', 'manufacturing', 'service', 'manufacturing_en',
              'default_en', 'education', 'catering')
DB_TYPES = ('sqlite', 'mysql', 'postgresql', 'opengauss', 'kingbase', 'dm', 'polardb_pg')
REMOTE_DB_TYPES = ('mysql', 'postgresql', 'opengauss', 'kingbase', 'dm', 'polardb_pg')

STEP_TEMPLATES = {
    1: 'admin/setup/step1_env.html',
    2: 'admin/setup/step2_database.html',
    3: 'admin/setup/step3_security.html',
    4: 'admin/setup/step4_demo.html',
}

_INSTANCE_DIR = os.path.join(BASE_DIR, 'instance')
_STATE_PATH = os.path.join(_INSTANCE_DIR, '.setup_state.json')
_INSTALLED_MARKER = os.path.join(_INSTANCE_DIR, '.installed')


class _InstallError(Exception):
    """安装阶段失败（携带面向用户的原因）。"""


# ============================================================
# 状态存储
# ============================================================

def _load_state() -> dict[str, Any]:
    try:
        with open(_STATE_PATH, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(state: dict[str, Any]) -> None:
    os.makedirs(_INSTANCE_DIR, exist_ok=True)
    tmp = f'{_STATE_PATH}.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    os.replace(tmp, _STATE_PATH)
    try:
        os.chmod(_STATE_PATH, 0o600)
    except OSError as e:
        current_app.logger.warning('设置向导状态文件权限失败：%s', e)


def _clear_state() -> None:
    try:
        os.remove(_STATE_PATH)
    except OSError:
        pass


# ============================================================
# 环境信息
# ============================================================

def _is_initialized() -> bool:
    return User.query.filter_by(is_deleted=False).first() is not None


def _db_managed_by_env() -> bool:
    """数据库由环境变量托管（Docker Compose 通过 ZHYCMS_DB_URI 注入）。"""
    return bool(os.environ.get('ZHYCMS_DB_URI') or os.environ.get('ZHOCMS_DB_URI'))


def _current_db_backend() -> str:
    uri = current_app.config.get('SQLALCHEMY_DATABASE_URI', '') or ''
    if uri.startswith('opengauss'):
        return 'opengauss'
    if uri.startswith('kingbase'):
        return 'kingbase'
    if uri.startswith('polardb_pg'):
        return 'polardb_pg'
    if uri.startswith('dm+') or uri.startswith('dm:'):
        return 'dm'
    if uri.startswith('mysql'):
        return 'mysql'
    if uri.startswith('postgresql'):
        return 'postgresql'
    return 'sqlite'


_DB_LABELS = {
    'sqlite': 'SQLite', 'mysql': 'MySQL', 'postgresql': 'PostgreSQL',
    'opengauss': 'openGauss', 'kingbase': 'KingbaseES',
    'dm': '达梦 DM8', 'polardb_pg': 'PolarDB for PostgreSQL',
}


def _current_db_label() -> str:
    """当前生效引擎的数据库类型显示名。"""
    return _DB_LABELS.get(_current_db_backend(), 'SQLite')


def _dep_available(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _env_report() -> dict[str, Any]:
    py = sys.version_info
    instance_ok = False
    try:
        os.makedirs(_INSTANCE_DIR, exist_ok=True)
        instance_ok = os.access(_INSTANCE_DIR, os.W_OK)
    except OSError:
        instance_ok = False

    deps = [
        ('Flask', _dep_available('flask'), True),
        ('SQLAlchemy', _dep_available('sqlalchemy'), True),
        ('cryptography（敏感配置加密）', _dep_available('cryptography'), True),
        ('gmssl（国密算法，可选）', _dep_available('gmssl'), False),
        ('PyMySQL（MySQL 驱动）', _dep_available('pymysql'), False),
        ('psycopg2（PG/openGauss/Kingbase/PolarDB 驱动）', _dep_available('psycopg2'), False),
        ('dmPython（达梦 DM8 驱动）', _dep_available('dmPython'), False),
        ('Redis（可选缓存/会话）', _dep_available('redis'), False),
    ]
    return {
        'python_version': f'{py.major}.{py.minor}.{py.micro}',
        'python_ok': py >= (3, 9),
        'instance_dir': _INSTANCE_DIR,
        'instance_writable': instance_ok,
        'deps': deps,
        'installed': os.path.exists(_INSTALLED_MARKER) or _is_initialized(),
    }


def _cache_summary() -> str:
    if current_app.config.get('SESSION_TYPE') == 'redis':
        # 启动时已通过 INFO server 识别后端（openAMDC / Redis），此处直接按
        # 识别结果展示，避免把协议同构的 openAMDC 误标为 Redis。
        if current_app.config.get('ZHYCMS_REDIS_FLAVOR') == 'openamdc':
            return _gettext('openAMDC（环境变量 REDIS_URL 已启用）')
        return _gettext('Redis（环境变量 REDIS_URL 已启用）')
    return _gettext('内置缓存（SimpleCache + Cookie Session）')


# ============================================================
# 路由
# ============================================================

@setup_bp.route('/setup')
def index() -> Response:
    if _is_initialized():
        flash(_gettext('系统已初始化，请直接登录'), 'info')
        return redirect(url_for('admin_auth.login'))
    state = _load_state()
    step = max(1, min(int(state.get('max_step', 1)), 4))
    return redirect(url_for('setup.step', step=step))


@setup_bp.route('/setup/step/<int:step>')
def step(step: int) -> Response | str:
    if _is_initialized():
        flash(_gettext('系统已初始化，请直接登录'), 'info')
        return redirect(url_for('admin_auth.login'))
    if step not in STEP_TEMPLATES:
        abort(404)
    state = _load_state()
    max_step = max(1, int(state.get('max_step', 1)))
    if step > max_step:
        return redirect(url_for('setup.step', step=max_step))
    return render_template(STEP_TEMPLATES[step], **_step_context(step, state))


@setup_bp.route('/setup/step/<int:step>', methods=['POST'])
def save_step(step: int) -> Response | str:
    if _is_initialized():
        return redirect(url_for('admin_auth.login'))
    if step not in (1, 2, 3):
        abort(404)
    state = _load_state()
    max_step = max(1, int(state.get('max_step', 1)))
    if step > max_step:
        return redirect(url_for('setup.step', step=max_step))

    if step == 1:
        state['max_step'] = max(max_step, 2)
        _save_state(state)
        return redirect(url_for('setup.step', step=2))

    if step == 2:
        data, error = _collect_database()
        if error:
            flash(error, 'danger')
            return render_template(STEP_TEMPLATES[2],
                                   **_step_context(2, state, db_override=data))
        state['database'] = data
        state['max_step'] = max(max_step, 3)
        _save_state(state)
        return redirect(url_for('setup.step', step=3))

    # step == 3
    data, error = _collect_security()
    if error:
        flash(error, 'danger')
        return render_template(STEP_TEMPLATES[3],
                               **_step_context(3, state, security_override=data))
    state['security'] = data
    state['max_step'] = max(max_step, 4)
    _save_state(state)
    return redirect(url_for('setup.step', step=4))


@setup_bp.route('/setup/test-connection', methods=['POST'])
@limiter.limit('20 per minute')
def test_connection_api() -> Any:
    if _is_initialized():
        return jsonify({'ok': False, 'message': _gettext('系统已初始化')}), 403
    db_type = (request.form.get('db_type') or 'sqlite').strip()
    if db_type == 'sqlite' or db_type not in DB_TYPES:
        return jsonify({'ok': True, 'message': _gettext('SQLite 无需连接测试')})
    host = (request.form.get('db_host') or '').strip()
    name = (request.form.get('db_name') or '').strip()
    user = (request.form.get('db_user') or '').strip()
    password = request.form.get('db_password') or ''
    port = (request.form.get('db_port') or '').strip()
    if not host or not name or not user:
        return jsonify({'ok': False,
                        'message': _gettext('请填写完整的数据库连接信息（主机、数据库名、用户名）')})
    try:
        uri = build_uri(db_type, host, port or str(DEFAULT_PORTS[db_type]),
                        name, user, password)
    except ValueError as e:
        return jsonify({'ok': False, 'message': str(e)})
    ok, message = test_connection(uri)
    return jsonify({'ok': ok, 'message': message})


@setup_bp.route('/setup/install', methods=['POST'])
@limiter.limit('10 per minute')
def install() -> Response | str:
    if os.path.exists(_INSTALLED_MARKER):
        return redirect(url_for('setup.done'))

    state = _load_state()
    if int(state.get('max_step', 1)) < 4:
        flash(_gettext('请先完成前面的安装步骤'), 'danger')
        return redirect(url_for('setup.step', step=max(1, int(state.get('max_step', 1)))))
    if _is_initialized() and not state.get('install_started'):
        flash(_gettext('系统已初始化，请直接登录'), 'info')
        return redirect(url_for('admin_auth.login'))

    demo = _collect_demo()
    state['demo'] = demo
    state['plugins'] = demo['plugins']
    state['install_started'] = True
    phases: list[dict[str, Any]] = []

    def run(
        name: str, func: Callable[[dict[str, Any]], str | None]
    ) -> None:
        try:
            detail = func(state) or ''
            phases.append({'name': name, 'ok': True, 'detail': detail})
        except _InstallError:
            raise
        except Exception as e:  # noqa: BLE001 统一转为安装失败提示
            current_app.logger.exception('初始化阶段失败：%s', name)
            raise _InstallError(_gettext('%(phase)s失败：%(error)s') % {
                'phase': name, 'error': e})

    try:
        run(_gettext('写入加密配置'), _phase_crypto)
        run(_gettext('构建数据库'), _phase_database)
        run(_gettext('初始化站点设置'), _phase_settings)
        run(_gettext('创建管理员'), _phase_admin)
        run(_gettext('生成演示数据与插件'), _phase_demo)
    except _InstallError as e:
        state['phases'] = phases
        _save_state(state)
        flash(str(e), 'danger')
        return render_template(STEP_TEMPLATES[4],
                               **_step_context(4, state, install_error=str(e)))

    with open(_INSTALLED_MARKER, 'w', encoding='utf-8') as f:
        f.write('installed\n')
    try:
        os.chmod(_INSTALLED_MARKER, 0o600)
    except OSError as e:
        current_app.logger.warning('写入安装标记权限失败：%s', e)

    state['phases'] = phases
    state['installed'] = True
    _save_state(state)
    return redirect(url_for('setup.done'))


@setup_bp.route('/setup/done')
def done() -> Response | str:
    installed = os.path.exists(_INSTALLED_MARKER) or _is_initialized()
    if not installed:
        return redirect(url_for('setup.index'))
    state = _load_state()
    phases = state.get('phases') or []
    _clear_state()
    return render_template('admin/setup/done.html', phases=phases,
                           current=5, max_step=4)


@setup_bp.route('/setup/status')
def status() -> Response:
    state = _load_state()
    return jsonify({
        'initialized': os.path.exists(_INSTALLED_MARKER) or _is_initialized(),
        'max_step': int(state.get('max_step', 1)),
        'install_started': bool(state.get('install_started')),
        'installed': bool(state.get('installed')),
    })


@setup_bp.route('/setup/progress')
def progress() -> Response:
    state = _load_state()
    if state.get('installed'):
        status_text = 'done'
    elif state.get('install_started'):
        status_text = 'installing'
    else:
        status_text = 'idle'
    return jsonify({'status': status_text, 'phases': state.get('phases') or []})


# ============================================================
# 表单收集与校验
# ============================================================

def _step_context(
    step: int,
    state: dict[str, Any],
    db_override: dict[str, Any] | None = None,
    security_override: dict[str, Any] | None = None,
    install_error: str | None = None,
) -> dict[str, Any]:
    database = db_override or state.get('database') or {}
    security = security_override or state.get('security') or {}
    ctx = {
        'current': step,
        'max_step': max(1, int(state.get('max_step', 1))),
        'db_managed': _db_managed_by_env(),
        'db_types': DB_TYPES,
        'db_labels': _DB_LABELS,
        'default_ports': DEFAULT_PORTS,
        'db': database,
        'db_current_backend': _current_db_backend(),
        'db_current_label': _DB_LABELS.get(_current_db_backend(), 'SQLite'),
        'security': security,
        'crypto_profile': security.get('crypto_profile') or current_profile(),
        'profiles': (PROFILE_INTL, PROFILE_GM),
        'gm_available': get_provider(profile=PROFILE_GM).is_available(),
        'password_policy': get_password_policy(),
        'password_policy_hint': password_policy_hint,
        'plugins': state.get('plugins') or list(VISIBLE_PLUGINS),
        'visible_plugins': VISIBLE_PLUGINS,
        'demo_type': (state.get('demo') or {}).get('demo_type') or 'manufacturing',
        'demo_types': DEMO_TYPES,
        'cache_summary': _cache_summary(),
        'install_error': install_error,
    }
    if step == 1:
        ctx['env'] = _env_report()
    if step == 4:
        ctx['summary'] = _summary(state)
    return ctx


def _collect_database() -> tuple[dict[str, Any], str | None]:
    """收集并校验数据库配置；返回 (data, error)。"""
    if _db_managed_by_env():
        return {
            'managed': True,
            'db_type': _current_db_backend(),
        }, None

    db_type = (request.form.get('db_type') or 'sqlite').strip()
    if db_type not in DB_TYPES:
        return {'db_type': 'sqlite'}, _gettext('不支持的数据库类型')

    if db_type == 'sqlite':
        return {'managed': False, 'db_type': 'sqlite'}, None

    host = (request.form.get('db_host') or '').strip()
    name = (request.form.get('db_name') or '').strip()
    user = (request.form.get('db_user') or '').strip()
    password = request.form.get('db_password') or ''
    port = (request.form.get('db_port') or '').strip() or str(DEFAULT_PORTS[db_type])
    data: dict[str, Any] = {
        'managed': False, 'db_type': db_type, 'host': host, 'port': port,
        'database': name, 'user': user, 'password': password,
    }
    if not host or not name or not user:
        return data, _gettext('请填写完整的数据库连接信息（主机、数据库名、用户名）')
    try:
        uri = build_uri(db_type, host, port, name, user, password)
    except ValueError as e:
        return data, _gettext('数据库连接信息有误：%(error)s') % {'error': e}
    ok, message = test_connection(uri)
    if not ok:
        return data, message
    return data, None


def _collect_security() -> tuple[dict[str, Any], str | None]:
    """收集并校验安全与管理员信息；返回 (data, error)。"""
    security: dict[str, Any] = {
        'username': (request.form.get('username') or '').strip(),
        'nickname': (request.form.get('nickname') or '').strip(),
        'crypto_profile': (request.form.get('crypto_profile') or PROFILE_INTL).strip(),
        'password': request.form.get('password') or '',
        'password_confirm': request.form.get('password_confirm') or '',
    }
    username = security['username']
    password = security['password']
    if len(username) < 3:
        return security, _gettext('管理员账号至少 3 个字符')
    if security['crypto_profile'] not in (PROFILE_INTL, PROFILE_GM):
        return security, _gettext('不支持的加密算法')
    if security['crypto_profile'] == PROFILE_GM and not get_provider(profile=PROFILE_GM).is_available():
        return security, _gettext('国密算法依赖不可用（缺少 gmssl 或 OpenSSL 未提供 SM3），请选择国际算法')
    ok, message = validate_password(password)
    if not ok:
        return security, message
    if password != security['password_confirm']:
        return security, _gettext('两次输入的密码不一致')
    return security, None


def _collect_demo() -> dict[str, Any]:
    demo_type = (request.form.get('demo_type') or 'none').strip()
    if demo_type not in DEMO_TYPES:
        demo_type = 'none'
    plugins = [s for s in request.form.getlist('plugins') if s in SETUP_PLUGINS]
    return {'demo_type': demo_type, 'plugins': plugins}


def _summary(state: dict[str, Any]) -> dict[str, Any]:
    database = state.get('database') or {}
    security = state.get('security') or {}
    demo = state.get('demo') or {}
    return {
        'database': _gettext('由部署环境托管') if database.get('managed')
        else _DB_LABELS.get(cast(str, database.get('db_type')), 'SQLite'),
        'host': database.get('host') or '-',
        'database_name': database.get('database') or '-',
        'user': database.get('user') or '-',
        'crypto_profile': security.get('crypto_profile') or PROFILE_INTL,
        'admin': security.get('username') or '-',
        'demo_type': demo.get('demo_type') or 'none',
        'plugins': demo.get('plugins') or [],
    }


# ============================================================
# 安装阶段
# ============================================================

def _phase_crypto(state: dict[str, Any]) -> str:
    security = state.get('security') or {}
    profile = security.get('crypto_profile') or PROFILE_INTL
    set_profile(profile)
    return _gettext('加密算法：%(profile)s') % {'profile': profile}


def _phase_database(state: dict[str, Any]) -> str:
    database = state.get('database') or {}
    if database.get('managed'):
        return _gettext('使用部署环境托管的数据库')
    db_type = database.get('db_type') or 'sqlite'
    if db_type == 'sqlite':
        clear_db_config()
        return 'SQLite'

    uri = build_uri(db_type, database.get('host'), database.get('port'),
                    database.get('database'), database.get('user'),
                    database.get('password'))
    ok, message = test_connection(uri)
    if not ok:
        raise _InstallError(message)

    old_uri = current_app.config.get('SQLALCHEMY_DATABASE_URI')
    try:
        save_db_config(db_type, uri, meta={
            'host': database.get('host'), 'port': int(database.get('port') or 0),
            'database': database.get('database'), 'user': database.get('user'),
        })
        switch_engine(current_app, db, uri)
        # 与 create_app 启动流程一致：先建表，再按目标库状态 stamp/upgrade。
        # 新库（无 users 表）建表后 stamp 最新版本，避免下次重启把已建好的
        # 全量 schema 当作旧库从 baseline 重新升级而失败。
        from sqlalchemy import inspect as _sqla_inspect
        from ..startup.alembic import _alembic_bootstrap
        pre_exist = _sqla_inspect(db.engine).has_table('users')
        db.create_all()
        _alembic_bootstrap(cast(Any, current_app)._get_current_object(),
                           _pre_create_tables_exist=pre_exist)
    except Exception as e:
        clear_db_config()
        try:
            switch_engine(current_app, db, cast(str, old_uri))
        except Exception as exc:
            current_app.logger.warning('数据库切换失败后回退原库也失败：%s', exc)
        raise _InstallError(_gettext('切换到 %(dbtype)s 失败，已回退到原数据库：%(error)s') % {
            'dbtype': _DB_LABELS.get(db_type, db_type), 'error': e})
    return _DB_LABELS.get(db_type, db_type)


def _phase_settings(state: dict[str, Any]) -> str:
    init_default_settings()
    security = state.get('security') or {}
    from ..models.setting import Setting
    Setting.set('crypto_profile', security.get('crypto_profile') or PROFILE_INTL)
    db.session.commit()
    return _gettext('默认站点设置已写入')


def _phase_admin(state: dict[str, Any]) -> str:
    security = state.get('security') or {}
    admin = create_admin(cast(str, security.get('username')), cast(str, security.get('password')),
                         nickname=security.get('nickname') or '超级管理员')
    if admin is None:
        return _gettext('已存在管理员账号，跳过')
    return cast(str, security.get('username'))


def _phase_demo(state: dict[str, Any]) -> str:
    demo = state.get('demo') or {}
    demo_type = demo.get('demo_type') or 'none'
    plugins = list(demo.get('plugins') or [])
    warnings: list[str] = []

    if demo_type in ('manufacturing', 'service', 'manufacturing_en',
                     'default_en', 'education', 'catering'):
        from ..plugin_system import enable_plugin, run_demo_data_hooks
        auto_plugins = {'banner', 'friend_link', 'form'}
        if demo_type in ('manufacturing', 'manufacturing_en'):
            auto_plugins.add('product')
        elif demo_type == 'education':
            auto_plugins.add('tutorial')
        for slug in dict.fromkeys(list(plugins) + sorted(auto_plugins)):
            if slug not in SETUP_PLUGINS and slug not in auto_plugins:
                continue
            err = enable_plugin(slug)
            if err:
                warnings.append(_gettext('插件启用失败：%(error)s') % {'error': err})

        if demo_type in ('manufacturing', 'service', 'education', 'catering'):
            generate_demo_data(industry=demo_type)
            warnings.extend(_demo_hook_warnings(demo_type))
        elif demo_type == 'manufacturing_en':
            from ..models.setting import Setting
            Setting.set('i18n_enable', '1')
            Setting.set('i18n_default_locale', 'en')
            Setting.set('i18n_available_locales', 'zh,en')
            generate_demo_data(industry='manufacturing_en')
            warnings.extend(_demo_hook_warnings('manufacturing_en'))
        elif demo_type == 'default_en':
            from ..models.setting import Setting
            Setting.set('i18n_enable', '1')
            Setting.set('i18n_default_locale', 'en')
            Setting.set('i18n_available_locales', 'zh,en')
            Setting.set('site_theme', 'default_en')
    else:
        from ..plugin_system import enable_plugin
        for slug in plugins:
            err = enable_plugin(slug)
            if err:
                warnings.append(_gettext('插件启用失败：%(error)s') % {'error': err})

    state['demo_warnings'] = warnings
    return _gettext('演示数据：%(demo)s') % {'demo': demo_type}


def _demo_hook_warnings(demo_type: str) -> list[str]:
    from ..plugin_system import run_demo_data_hooks
    warnings: list[str] = []
    for slug, err in run_demo_data_hooks(demo_type):
        warnings.append(_gettext('插件 %(slug)s 演示数据生成失败：%(error)s') % {
            'slug': slug, 'error': err})
    return warnings
