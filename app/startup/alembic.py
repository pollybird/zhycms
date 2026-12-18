"""Alembic 迁移引导（新装 stamp / 旧库 baseline + upgrade / 重复版本清理）。"""
from __future__ import annotations

import os

from typing import Any

from flask import Flask

from ..extensions import db


def _dedupe_alembic_version(app: Flask) -> None:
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
        from ..config import BASE_DIR
        directory = os.path.join(BASE_DIR, 'migrations')
        cfg = app.extensions['migrate'].migrate.get_config(directory)
        script = ScriptDirectory.from_config(cfg)

        def _ancestors(rev_id: str) -> set[str]:
            out: set[str] = set()
            stack = [rev_id]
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


def _alembic_bootstrap(app: Flask, _pre_create_tables_exist: bool | None = None) -> None:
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
