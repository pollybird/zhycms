"""Pytest 公共 fixture（v2.6.0）。

隔离策略：
  - SQLite 临时库（ZHYCMS_DB_URI 环境变量），每个测试 session 共享一个库；
  - 临时 instance 目录（搜索索引、上传文件、备份均指向临时路径）；
  - TESTING 模式关闭 APScheduler、邮件发送；
  - 搜索索引根目录 monkeypatch 到临时目录。

用法：
  client       → 未登录测试客户端
  admin_client → 超管登录的客户端（session 注入，绕验证码）
  app          → Flask 应用实例
"""
from __future__ import annotations

import sys
try:
    import sqlite3
    sqlite3.sqlite_version
except Exception:
    import pysqlite3
    sys.modules['sqlite3'] = pysqlite3
    sys.modules['sqlite3.dbapi2'] = pysqlite3.dbapi2

import os
import re
import tempfile
from pathlib import Path

from typing import Any, Iterator

import pytest
from flask import Flask
from flask.testing import FlaskClient


def pytest_addoption(parser: Any) -> None:
    """v3.1.7：覆盖率门禁专用开关。

    spacy_pkuseg 为 Cython 编译扩展，在部分 Python 版本/平台上与 coverage
    的追踪核心冲突，导致覆盖率无法采集。--no-cython 用纯 Python 分词兜底，
    仅影响覆盖率运行，正常测试仍使用 pkuseg。
    """
    parser.addoption(
        '--no-cython', action='store_true', default=False,
        help='覆盖率运行时跳过 Cython 分词器（spacy_pkuseg），改用纯 Python 兜底分词',
    )


class _PurePythonSegmenter:
    """--no-cython 下的分词兜底：ASCII 单词整体保留，CJK 按单字切分。

    tokenize() 的对外契约（空格连接、小写、无纯标点 token）保持不变；
    索引与查询走同一分词器，因此检索结果仍然一致。
    """

    def cut(self, text: str | None) -> list[str]:
        return re.findall(r'[A-Za-z0-9_]+|[\u4e00-\u9fff]', text or '')


@pytest.fixture(scope='session', autouse=True)
def _disable_cython_tokenizer(pytestconfig: Any) -> None:
    """--no-cython 时把分词器替换为纯 Python 实现（session 级生效）。"""
    if not pytestconfig.getoption('--no-cython'):
        return
    import app.utils.tokenizer as tokenizer
    seg = _PurePythonSegmenter()
    tokenizer.get_segmenter = lambda: seg
    tokenizer._seg = seg


# 确保项目根目录在 PYTHONPATH
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# 测试环境变量（在 import app 之前设置）
_TMP_INSTANCE = tempfile.mkdtemp(prefix='zhycms_test_instance_')
_TMP_DB = os.path.join(_TMP_INSTANCE, 'test.db')
os.environ['ZHYCMS_DB_URI'] = f'sqlite:///{_TMP_DB}'
os.environ['ZHYCMS_ENV'] = 'testing'  # 不触发 ProductionConfig
os.environ.setdefault('ZHYCMS_SECRET_KEY', 'test-secret-key-for-pytest-only')
# v3.4.1：真正关掉内置 APScheduler。TESTING 配置本身并不阻止 create_app() 启动
# 调度器，10 秒的 Webhook 投递/浏览量回写等后台任务会与用例抢同一 SQLite 库与同一批
# 事件行（WebhookEvent 被后台线程 claim 成 delivering 后用例再断言就会失败），
# 造成与执行顺序/耗时相关的偶发失败。
os.environ['ZHYCMS_SCHEDULER_ENABLED'] = '0'

# 搜索索引隔离
_SEARCH_INDEX_DIR = os.path.join(_TMP_INSTANCE, 'search_index')
os.makedirs(_SEARCH_INDEX_DIR, exist_ok=True)

# v3.1.1 CSRF：测试客户端统一使用的 Session CSRF Token
TEST_CSRF_TOKEN = 'test-csrf-token'
# v3.1.1 H1 API fail-closed：测试客户端统一使用的 API 静态令牌
TEST_API_TOKEN = 'test-api-token'


def make_png_1x1(color: tuple[int, int, int] = (255, 0, 0)) -> bytes:
    """用 Pillow 生成合法的 1×1 PNG 字节（v3.4.1）。

    手写的 PNG 十六进制常量极易把 IDAT 的 CRC 写错：装有系统 libmagic 时
    会被 python-magic 判为 image/png 而"碰巧通过"，但无 libmagic 时上传校验
    回退内置嗅探（Pillow verify），坏 CRC 会抛 SyntaxError 导致上传被拒。
    统一由 Pillow 编码，保证任何环境都是合法 PNG。
    """
    import io as _io

    from PIL import Image

    buf = _io.BytesIO()
    Image.new('RGB', (1, 1), color).save(buf, format='PNG')
    return buf.getvalue()


@pytest.fixture
def png_1x1() -> bytes:
    """合法的最小 PNG（1×1）字节，供上传类用例复用。"""
    return make_png_1x1()


def make_client(app: Flask) -> FlaskClient:
    """构造带自动注入的测试客户端（供 fixture 与需要裸客户端的测试复用）。

    自动注入：
      - Session 预置 _csrf_token，POST/PUT/PATCH/DELETE 自动附加
        X-CSRF-Token 头（v3.1.1 全站 CSRF 校验）；
      - 所有请求自动附加 X-API-Token 头（v3.1.1 API fail-closed），
        且每个用例开始时把 Setting.api_token 重置为该值；调用方显式
        传入 X-API-Token 时不再覆盖。
    """
    c = app.test_client()
    with c.session_transaction() as sess:
        sess['_csrf_token'] = TEST_CSRF_TOKEN
    orig_open = c.open

    def open_with_auto(*args: Any, **kwargs: Any) -> Any:
        method = kwargs.get('method')
        if method is None and len(args) >= 2:
            method = args[1]
        state_changed = isinstance(method, str) and method.upper() in (
            'POST', 'PUT', 'PATCH', 'DELETE')
        headers = kwargs.get('headers')
        if headers is None:
            items: list[tuple[Any, ...]] = []
        elif isinstance(headers, dict):
            items = list(headers.items())
        else:
            items = [tuple(p) for p in headers]
        names = {str(k).lower() for k, _ in items}
        if state_changed and 'x-csrf-token' not in names:
            items.append(('X-CSRF-Token', TEST_CSRF_TOKEN))
        if 'x-api-token' not in names:
            items.append(('X-API-Token', TEST_API_TOKEN))
        kwargs['headers'] = dict(items)
        return orig_open(*args, **kwargs)

    c.open = open_with_auto
    return c


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    """未登录测试客户端（自动携带 CSRF Token 与 API Token）。"""
    # 每用例重置 api_token，避免前序用例（如门控测试）残留空值/私值
    from app.extensions import db
    from app.models.setting import Setting
    with app.app_context():
        Setting.set('api_token', TEST_API_TOKEN)
        db.session.commit()
    return make_client(app)


@pytest.fixture(scope='session')
def app() -> Iterator[Flask]:
    """创建测试应用（session 级单例）。"""
    from app import create_app
    from app.extensions import db

    app = create_app()
    app.config['TESTING'] = True
    app.config['WTF_CSRF_ENABLED'] = False
    app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{_TMP_DB}'

    # 搜索索引根目录隔离
    import app.utils.search as search_mod
    search_mod._get_index_root = lambda: _SEARCH_INDEX_DIR

    # 种子数据放在独立 context 中完成并**及时关闭**：
    # Flask RequestContext.push() 会复用同 app 的活动 app context，
    # 若 fixture 跨 yield 持有 context，整个测试 session 的请求将共享
    # 同一个 g，flask-login 的 g._login_user 会被首个请求永久缓存，
    # 导致 session 注入式登录（_user_id）在第二次起全部失效。
    with app.app_context():
        db.create_all()
        # 种子数据（先建权限点，再建角色，保证角色-权限关联可 join）
        from app.models.rbac import Permission, Role
        from app.models.setting import Setting
        from app.models.user import User
        Permission.ensure_presets()
        Role.ensure_presets()
        Setting.set('site_initialized', '1')
        Setting.set('i18n_enable', '0')
        # 超管用户
        admin = User.query.filter_by(username='admin').first()
        if not admin:
            admin = User(username='admin', is_super=True, is_deleted=False)
            admin.set_password('admin123')
            db.session.add(admin)
            db.session.commit()
    yield app

    # 清理
    import shutil
    shutil.rmtree(_TMP_INSTANCE, ignore_errors=True)


@pytest.fixture
def admin_client(app: Flask, client: FlaskClient) -> FlaskClient:
    """超管登录的客户端（绕验证码，直接 session 注入）。"""
    from app.extensions import db
    from app.models.user import User

    with app.app_context():
        admin = User.query.filter_by(username='admin', is_deleted=False).first()
        uid = str(admin.id)

    with client.session_transaction() as sess:
        sess['_user_id'] = uid
        sess['_fresh'] = True

    return client


@pytest.fixture(autouse=True)
def _reset_db(app: Flask) -> Iterator[None]:
    """每用例后回滚未提交的事务，保持 DB 干净。"""
    yield
    from app.extensions import db
    with app.app_context():
        db.session.rollback()


@pytest.fixture
def settings_snapshot(app: Flask) -> Iterator[None]:
    """settings 表整体快照，用例结束后完全还原。

    后台「设置」页是整表提交：即使只改一项，也会把其它表单字段按默认值落库。
    这类用例必须整体还原，否则会污染后续的密码策略/CSP/缓存开关等断言。
    """
    from app.core.proxy import reset_proxy_cache
    from app.extensions import db
    from app.models.setting import Setting
    with app.app_context():
        rows = [(r.key, r.site_id, r.value, r.description)
                for r in Setting.query.all()]
    try:
        yield
    finally:
        with app.app_context():
            Setting.query.delete(synchronize_session=False)
            for key, site_id, value, description in rows:
                db.session.add(Setting(key=key, site_id=site_id, value=value,
                                       description=description))
            db.session.commit()
        reset_proxy_cache(app)


@pytest.fixture
def db_session(app: Flask) -> Iterator[Any]:
    """每用例独立事务回滚（快速隔离，不互相污染）。"""
    from app.extensions import db
    with app.app_context():
        yield db.session
        db.session.rollback()


@pytest.fixture
def setup_harness(
    app: Flask, monkeypatch: Any, tmp_path: Path,
) -> dict[str, Any]:
    """v3.3.5 初始化向导测试脚手架：隔离状态文件并替换外部副作用。

    返回 ``{'saved': {...}, 'module': app.admin.setup}``；
    数据库配置在 install 阶段通过被替换的 ``save_db_config`` 记录到 saved。
    """
    import app.admin.setup as setup_mod

    saved: dict[str, Any] = {}
    monkeypatch.setattr(setup_mod, '_INSTANCE_DIR', str(tmp_path))
    monkeypatch.setattr(setup_mod, '_STATE_PATH', str(tmp_path / '.setup_state.json'))
    monkeypatch.setattr(setup_mod, '_INSTALLED_MARKER', str(tmp_path / '.installed'))
    monkeypatch.setattr(setup_mod, '_is_initialized', lambda: False)
    monkeypatch.setattr(setup_mod, '_db_managed_by_env', lambda: False)
    monkeypatch.setattr(setup_mod, 'test_connection', lambda uri: (True, '连接成功'))
    monkeypatch.setattr(
        setup_mod, 'save_db_config',
        lambda db_type, uri, meta=None: saved.update(
            db_type=db_type, uri=uri, meta=meta))
    monkeypatch.setattr(setup_mod, 'switch_engine', lambda *a, **kw: None)
    monkeypatch.setattr(setup_mod, 'init_default_settings', lambda: None)
    monkeypatch.setattr(setup_mod, '_phase_crypto', lambda state: 'crypto')
    monkeypatch.setattr(setup_mod, '_phase_settings', lambda state: 'settings')
    monkeypatch.setattr(setup_mod, '_phase_demo', lambda state: 'demo')
    monkeypatch.setattr(
        setup_mod, 'create_admin',
        lambda username, password, nickname=None: object())
    return {'saved': saved, 'module': setup_mod}
