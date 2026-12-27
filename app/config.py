import os
import secrets
import logging
from datetime import timedelta
from typing import Any

from flask import Flask

BASE_DIR = os.path.abspath(os.path.dirname(os.path.dirname(__file__)))

logger = logging.getLogger(__name__)


def _resolve_secret_key() -> str:
    """解析 SECRET_KEY。

    优先级：环境变量 ``ZHYCMS_SECRET_KEY``（兼容旧前缀 ``ZHOCMS_SECRET_KEY``）
    > ``instance/secret_key`` 持久化文件 > 首次启动自动生成随机密钥并落盘。

    安全修复（v2.4.1）：不再回退到源码中硬编码的默认密钥（CWE-798）。
    Flask 会话为客户端签名 Cookie，硬编码密钥会导致可离线伪造管理员会话。
    随机密钥持久化在 ``instance/secret_key``（权限 600，该目录已 gitignore）。
    存量部署首次启动会自动生成新密钥并使旧会话失效（需重新登录）。
    """
    env_key = os.environ.get('ZHYCMS_SECRET_KEY') or os.environ.get('ZHOCMS_SECRET_KEY')
    if env_key:
        return env_key
    key_path = os.path.join(BASE_DIR, 'instance', 'secret_key')
    try:
        if os.path.exists(key_path):
            with open(key_path, 'r', encoding='utf-8') as f:
                key = f.read().strip()
            if key:
                return key
    except OSError:
        pass
    # 生成随机密钥并持久化
    key = secrets.token_hex(32)
    try:
        os.makedirs(os.path.dirname(key_path), exist_ok=True)
        with open(key_path, 'w', encoding='utf-8') as f:
            f.write(key)
        os.chmod(key_path, 0o600)
    except OSError:
        # 无法落盘时也使用本次随机密钥（至少不使用硬编码值），仅影响重启后会话失效
        pass
    return key


def _resolve_trusted_proxy_count() -> int:
    """解析可信反向代理层数（v3.4.1）。

    ``ZHYCMS_TRUSTED_PROXY_COUNT``：0（默认）表示不信任任何
    ``X-Forwarded-*`` 请求头，适用于应用直接对外提供服务的部署；经 nginx /
    Docker 单层代理转发时设为 1；多级代理链按实际跳数递增。
    """
    raw = (os.environ.get('ZHYCMS_TRUSTED_PROXY_COUNT') or '0').strip()
    try:
        return max(0, int(raw))
    except ValueError:
        logger.warning(
            'ZHYCMS_TRUSTED_PROXY_COUNT 不是整数（%r），按 0 处理', raw)
        return 0


def _resolve_enc_key() -> str:
    """解析敏感配置加密密钥（v3.1.8 VULN-003，GitCode issue #12）。

    优先级：环境变量 ``ZHYCMS_ENC_KEY`` > ``instance/enc_key`` 持久化文件
    > 首次启动自动生成 Fernet 密钥并落盘（权限 0600）。

    用于 Setting 敏感键（oss_*_secret、*_password 等）的入库加密，
    与 SECRET_KEY 独立，轮换互不影响。密钥不可用时降级为明文存储并告警，
    不阻断启动。
    """
    env_key = os.environ.get('ZHYCMS_ENC_KEY')
    if env_key:
        return env_key
    key_path = os.path.join(BASE_DIR, 'instance', 'enc_key')
    try:
        if os.path.exists(key_path):
            with open(key_path, 'r', encoding='utf-8') as f:
                key = f.read().strip()
            if key:
                return key
    except OSError:
        pass
    try:
        from cryptography.fernet import Fernet
        key = Fernet.generate_key().decode('ascii')
    except Exception as e:
        logger.warning('cryptography 不可用，敏感配置加密未启用：%s', e)
        return ''
    try:
        os.makedirs(os.path.dirname(key_path), exist_ok=True)
        with open(key_path, 'w', encoding='utf-8') as f:
            f.write(key)
        os.chmod(key_path, 0o600)
    except OSError:
        # 无法落盘时仍使用本次随机密钥，重启后已加密数据将无法解密（告警提示配置环境变量）
        logger.warning('加密密钥无法持久化到 %s，建议配置环境变量 ZHYCMS_ENC_KEY', key_path)
    return key


def _resolve_database_uri() -> str:
    """按优先级解析启动时的数据库 URI。

    优先级：环境变量 ZHYCMS_DB_URI > instance/db_config.json（初始化向导所存）
    > 默认 SQLite。延迟导入 dbconfig 以避免潜在循环依赖。

    兼容说明：v2.1 前环境变量前缀为 ZHOCMS_（历史拼写差异），
    仍作为回退读取，未来版本将移除。
    """
    env_uri = os.environ.get('ZHYCMS_DB_URI') or os.environ.get('ZHOCMS_DB_URI')
    if env_uri:
        return env_uri
    try:
        from app.utils.dbconfig import load_db_uri
        saved = load_db_uri()
        if saved:
            return saved
    except Exception as e:
        # 应用上下文外（配置加载期）：配置文件缺失或损坏时回退默认库，保证可进入初始化向导
        logger.warning('读取数据库配置文件失败，回退默认 SQLite：%s', e)
    return 'sqlite:///' + os.path.join(BASE_DIR, 'instance', 'zhycms.db')


def build_engine_options(uri: str | None) -> dict[str, Any]:
    """按数据库 URI 返回 SQLAlchemy 引擎参数。

    openGauss / KingbaseES / PolarDB for PostgreSQL / 达梦 DM8 多部署在独立数据库
    主机上，显式约束连接池与超时，避免网络异常时请求长时间阻塞；其它后端保持
    既有的 ``pool_pre_ping`` 行为。
    """
    options: dict[str, Any] = {'pool_pre_ping': True}
    try:
        from sqlalchemy.engine import make_url
        backend = make_url(uri or '').get_backend_name()
    except Exception:
        return options
    if backend == 'dm':
        # dmPython 的连接超时参数为 connection_timeout（秒），不支持
        # PostgreSQL 的 connect_timeout / application_name，不能沿用下方分支。
        options.update({
            'pool_size': 10,
            'max_overflow': 20,
            'pool_recycle': 1800,
            'pool_timeout': 30,
            'connect_args': {'connection_timeout': 5},
        })
    elif backend in ('opengauss', 'kingbase', 'polardb_pg'):
        options.update({
            'pool_size': 10,
            'max_overflow': 20,
            'pool_recycle': 1800,
            'pool_timeout': 30,
            'connect_args': {
                'connect_timeout': 5,
                'application_name': 'zhycms',
            },
        })
    return options


# 仓库内公开的测试固定密钥；生产环境误用时由 create_app 拦截。
TESTING_SECRET_KEY_FALLBACK = 'test-secret-key-for-pytest-only'


class Config:
    # 基础配置（SECRET_KEY：环境变量 > instance/secret_key 持久化 > 首次启动生成）
    SECRET_KEY = _resolve_secret_key()
    # v3.1.8 VULN-003：敏感配置加密密钥（环境变量 > instance/enc_key > 首次启动生成）
    ZHYCMS_ENC_KEY = _resolve_enc_key()

    # v2.5.0：Redis URL（可选）。有环境变量 REDIS_URL 且 Redis 可达时自动启用
    # Redis 缓存 + 服务端 Session；无则回退 SimpleCache + Cookie Session。
    # 后台「系统设置 → Redis 缓存」仅展示运行状态，不可手动开关。
    REDIS_URL = os.environ.get('REDIS_URL', '')

    # v3.4.1：可信反向代理层数。>0 时启用 ProxyFix，让 remote_addr /
    # url_scheme 取自 X-Forwarded-For / X-Forwarded-Proto（限流键、审计日志、
    # 异地登录判断与 sitemap 绝对地址随之正确）；0 表示直连部署，不信任请求头。
    ZHYCMS_TRUSTED_PROXY_COUNT = _resolve_trusted_proxy_count()

    # 会话安全（v2.4.1）：显式 SameSite，HTTPS 下启用 Secure（生产环境由反向代理
    # 或 ZHYCMS_ENV=production 触发 ProductionConfig 中的 SESSION_COOKIE_SECURE）
    SESSION_COOKIE_SAMESITE = 'Lax'

    # 数据库 URI：ZHYCMS_DB_URI > instance/db_config.json > 默认 SQLite
    SQLALCHEMY_DATABASE_URI = _resolve_database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {'pool_pre_ping': True}

    # 文件上传
    UPLOAD_FOLDER = os.path.join(BASE_DIR, 'app', 'static', 'uploads')
    BACKUP_FOLDER = os.path.join(BASE_DIR, 'instance', 'backups')
    # v3.3.0：外部数据库备份工具目录（openGauss 的 gs_dump/gsql 与 PostgreSQL
    # 官方工具不通用）。未配置时按 PATH 查找。PolarDB-PG 可复用 PostgreSQL 工具。
    DB_DUMP_BIN_DIR = os.environ.get('ZHYCMS_DB_DUMP_BIN', '')

    # v3.3.6 安全：/healthz?detail=1 的全量详情默认只对后台登录态开放。
    # 运维脚本（容器探针、信创部署自检）用 ZHYCMS_HEALTH_TOKEN 提供
    # X-Health-Token 头即可取全量；该值为空表示不开放 token 通道。
    ZHYCMS_HEALTH_TOKEN = os.environ.get('ZHYCMS_HEALTH_TOKEN', '')
    # 显式放开匿名全量详情（仅限内网/自建调试，公网站点勿开）
    ZHYCMS_HEALTH_DETAIL_PUBLIC = (
        os.environ.get('ZHYCMS_HEALTH_DETAIL_PUBLIC', '').strip().lower()
        in ('1', 'true', 'yes', 'on'))
    MAX_CONTENT_LENGTH = 50 * 1024 * 1024  # 默认 50MB，单字段可在数据库配置中再约束

    # 会话
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=30)
    SESSION_COOKIE_HTTPONLY = True
    # v2.5.0：Redis Session/Cache 配置由 create_app 在 DB 初始化后动态注入
    # （读取 Setting.redis_enable / redis_url），此处仅保留默认值

    # 分页
    DEFAULT_PAGE_SIZE = 10

    # 后台每页显示条数
    ADMIN_PAGE_SIZE = 15

    # v2.6.3：API JWT 鉴权配置
    # JWT_SECRET_KEY 默认复用 SECRET_KEY，可通过 Setting 'jwt_secret_key' 独立配置
    JWT_TOKEN_LOCATION = ['headers']
    JWT_HEADER_NAME = 'Authorization'
    JWT_HEADER_TYPE = 'Bearer'
    JWT_ACCESS_TOKEN_EXPIRES = 15 * 60       # 15 分钟（秒）
    JWT_REFRESH_TOKEN_EXPIRES = 7 * 24 * 3600  # 7 天（秒）
    JWT_ERROR_MESSAGE_KEY = 'message'

    # v2.6.3：API 速率限制默认值（可在后台覆盖）
    API_RATE_LIMIT_LOGIN = '5 per minute'       # 登录端点每 IP
    API_RATE_LIMIT_READ = '120 per minute'      # 只读端点每 IP

    # 模块8：Flask-Caching 配置（默认 SimpleCache，create_app 中按 Setting 切 Redis）
    CACHE_TYPE = 'SimpleCache'
    CACHE_DEFAULT_TIMEOUT = 3600
    CACHE_DIR = os.path.join(BASE_DIR, 'instance', 'cache')

    # 图片缩略图与压缩临时目录
    IMAGE_TEMP_DIR = os.path.join(BASE_DIR, 'instance', 'image_cache')

    @staticmethod
    def init_app(app: Flask) -> None:
        os.makedirs(os.path.join(BASE_DIR, 'instance'), exist_ok=True)
        os.makedirs(os.path.join(BASE_DIR, 'app', 'static', 'uploads'), exist_ok=True)
        os.makedirs(os.path.join(BASE_DIR, 'instance', 'backups'), exist_ok=True)
        # SimpleCache 模式需要缓存目录，Redis 模式无 CACHE_DIR
        cache_dir = getattr(Config, 'CACHE_DIR', None)
        if cache_dir:
            os.makedirs(cache_dir, exist_ok=True)
        os.makedirs(Config.IMAGE_TEMP_DIR, exist_ok=True)


class DevelopmentConfig(Config):
    DEBUG = True
    ENV = 'development'


class ProductionConfig(Config):
    DEBUG = False
    ENV = 'production'
    # HTTPS 部署时会话 Cookie 仅通过 HTTPS 传输，防明文窃取
    SESSION_COOKIE_SECURE = True


class TestingConfig(Config):
    """v2.6.0 测试环境配置。"""
    TESTING = True
    DEBUG = True
    ENV = 'testing'
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        'ZHYCMS_DB_URI', 'sqlite:///:memory:')
    WTF_CSRF_ENABLED = False
    SECRET_KEY = os.environ.get('ZHYCMS_SECRET_KEY', TESTING_SECRET_KEY_FALLBACK)
    # v3.1.8：测试固定加密密钥（仅 pytest 使用，保证加解密用例可重复）
    ZHYCMS_ENC_KEY = os.environ.get(
        'ZHYCMS_ENC_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')


config = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'testing': TestingConfig,
    'default': DevelopmentConfig,
}
