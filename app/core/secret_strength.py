"""v3.3.7 安全：SECRET_KEY 强度校验。

v2.4.1 起 SECRET_KEY 已不再硬编码，但此前只拦截 TestingConfig 的固定测试值，
``changeme``、``123456`` 这类弱值仍可正常启动。本模块把强度规则收敛为纯函数，
由 ``create_app`` 在读取配置后、初始化扩展前调用：

- R1 非空；
- R2 长度不低于 32 位（与 HMAC-SHA256 密钥长度对齐）；
- R3 不命中常见弱值（含仓库示例值 ``changeme`` / ``your-secret`` 等）；
- R4 唯一字符数不低于 10（拦截 ``aaaa...`` 这类伪随机）。

失败策略按来源区分：显式设置的 ``ZHYCMS_SECRET_KEY`` 不合格时拒绝启动
（fail-closed），避免"本地能跑、上线才炸"；来自 ``instance/secret_key`` 的
存量弱值则重新生成并告警，防止老部署直接起不来。testing 环境整体豁免。
"""
import os
import secrets

from typing import Any, NoReturn

MIN_LENGTH = 32
MIN_DISTINCT_CHARS = 10

# 仓库与文档中出现过的示例值、常见占位符、以及 TestingConfig 固定值
WEAK_TOKENS = (
    'changeme', 'change-me', 'change_me', 'your-secret', 'your_secret',
    'ci-only-secret-key', 'test-secret-key-for-pytest-only',
    'password', 'passwd', 'secret', 'default', 'zhycms', 'example',
    'sample', 'admin', 'flask', 'test', 'dev',
)

_GENERATE_HINT = 'python -c "import secrets; print(secrets.token_hex(32))"'


def assess_secret_key(value: Any) -> tuple[bool, str]:
    """评估密钥强度。

    返回 ``(ok, reason)``：``ok`` 为 True 时 ``reason`` 为空串；
    否则 ``reason`` 为可直接展示给运维的中文原因。
    """
    if not isinstance(value, str) or not value.strip():
        return False, 'SECRET_KEY 为空'
    if len(value) < MIN_LENGTH:
        return False, '长度不足 %d 位（当前 %d 位）' % (MIN_LENGTH, len(value))
    normalized = value.strip().lower()
    for token in WEAK_TOKENS:
        if normalized == token or normalized.startswith(token) or normalized.endswith(token):
            return False, "命中弱密钥特征 '%s'" % token
    if len(set(value)) < MIN_DISTINCT_CHARS:
        return False, '字符重复度过高（唯一字符 %d 个，至少需要 %d 个）' % (
            len(set(value)), MIN_DISTINCT_CHARS)
    return True, ''


def secret_key_source() -> str:
    """当前生效密钥的来源：``env``（环境变量）或 ``file``（instance/secret_key）。"""
    if os.environ.get('ZHYCMS_SECRET_KEY') or os.environ.get('ZHOCMS_SECRET_KEY'):
        return 'env'
    from ..config import BASE_DIR
    if os.path.exists(os.path.join(BASE_DIR, 'instance', 'secret_key')):
        return 'file'
    return 'generated'


def _read_file_key(path: str) -> str:
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return f.read().strip()
    except OSError:
        return ''


def _regenerate_file_key() -> str | None:
    """重新生成随机密钥并覆盖 ``instance/secret_key``，返回最终生效的密钥。

    多 worker 同时启动时（gunicorn 未开 preload 时每个 worker 都会初始化应用），
    若不串行化，各 worker 会各自生成不同密钥并互相覆盖，导致会话随机失效。
    这里用文件锁串行化，并在拿到锁后二次检查磁盘上是否已是强密钥，是则直接复用。
    """
    from ..config import BASE_DIR
    path = os.path.join(BASE_DIR, 'instance', 'secret_key')
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
    except OSError:
        return None

    fcntl_module: Any = None
    try:
        import fcntl as _fcntl
        fcntl_module = _fcntl
    except ImportError:  # Windows 等无 fcntl 的平台退化为直接生成
        pass

    lock = None
    try:
        if fcntl_module is not None:
            lock = open(path + '.lock', 'w', encoding='utf-8')
            fcntl_module.flock(lock, fcntl_module.LOCK_EX)
        current = _read_file_key(path)
        if current and assess_secret_key(current)[0]:
            return current
        key = secrets.token_hex(32)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(key)
        os.chmod(path, 0o600)
    except OSError:
        return None
    finally:
        if lock is not None:
            try:
                fcntl_module.flock(lock, fcntl_module.LOCK_UN)
            finally:
                lock.close()
    return key


def _fail(app: Any, reason: str, source_label: str) -> NoReturn:
    message = (
        'SECRET_KEY 强度校验未通过（%s）：%s。'
        '请设置至少 %d 位的随机密钥，例如：%s'
        % (source_label, reason, MIN_LENGTH, _GENERATE_HINT)
    )
    app.logger.error(message)
    raise SystemExit(message)


def enforce_secret_key(app: Any, config_name: str, source: str | None = None) -> None:
    """在应用初始化早期强制执行强度校验；不合格时抛 ``SystemExit``。"""
    if config_name == 'testing':
        return
    ok, reason = assess_secret_key(app.config.get('SECRET_KEY'))
    if ok:
        return

    origin = source or secret_key_source()
    if origin == 'env':
        _fail(app, reason, '环境变量 ZHYCMS_SECRET_KEY')

    new_key = _regenerate_file_key()
    if not new_key:
        _fail(app, reason, 'instance/secret_key')
    app.config['SECRET_KEY'] = new_key
    app.logger.warning(
        'instance/secret_key 中的密钥强度不足（%s），已重新生成，'
        '既有登录会话将全部失效', reason)
