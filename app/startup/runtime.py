"""运行时配置与后台任务（JWT、Redis、搜索索引自检）。"""
from __future__ import annotations

import os

from flask import Flask

from ..extensions import db


def _init_jwt_config(app: Flask) -> None:
    """v3.2.1：JWT 密钥/过期时间初始化。

    必须在 Alembic bootstrap 之后调用，避免升级首启时 `settings` 表尚无
    `site_id` 列导致读取失败而回退临时密钥（并产生误导性告警）。
    """
    try:
        import secrets as _secrets
        from ..models.setting import Setting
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


def _resolve_redis_url(app: Flask) -> str | None:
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
        from ..services.redis_backend import describe as _describe_redis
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


def _maybe_rebuild_search_index(app: Flask) -> None:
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
        from ..constants import Search as _S
        from ..models.setting import Setting
        if Setting.get('search_engine', _S.DEFAULT_ENGINE) != _S.ENGINE_TANTIVY:
            return
        from ..utils.search import _get_index_root, rebuild_all, index_needs_rebuild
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

        def _bg() -> None:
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
