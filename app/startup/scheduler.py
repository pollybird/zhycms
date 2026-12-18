"""APScheduler 定时任务初始化（备份、清理、指标、Webhook 投递）。"""
from __future__ import annotations

import os
import re
import threading
import time
import uuid

from typing import Any

from flask import Flask

from ..extensions import cache, set_scheduler


def _acquire_scheduler_leadership(app: Flask) -> str | None:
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


def _start_leader_renewal(app: Flask, sched: Any, token: str) -> None:
    """后台线程续期领导者锁；锁丢失时停止当前进程的调度器。"""
    def _loop() -> None:
        with app.app_context():
            while True:
                time.sleep(30)
                try:
                    if cache.get('zhycms:sched:leader') != token:
                        app.logger.warning('调度器领导者锁已丢失，停止本进程调度器')
                        sched.shutdown(wait=False)
                        from ..services.runtime_guard import set_scheduler_role
                        set_scheduler_role('follower', app)
                        break
                    cache.set('zhycms:sched:leader', token, timeout=90)
                except Exception as e:
                    app.logger.warning('调度器领导者锁续期失败：%s', e)

    threading.Thread(target=_loop, daemon=True, name='zhycms-sched-leader').start()


def _setup_scheduler(app: Flask) -> Any:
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

    from ..services.runtime_guard import (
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
    def scheduled_backup_job() -> None:
        with app.app_context():
            from ..utils.backup_utils import run_scheduled_backup
            try:
                run_scheduled_backup()
            except Exception:
                app.logger.exception('scheduled backup failed')

    # 任务2：清理过期审计日志 + 过期备份 + 站点备份 + 到期回收站
    def cleanup_job() -> None:
        with app.app_context():
            from ..models import AuditLog, BackupRecord, Setting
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
                from ..services.site_backup import cleanup_expired_site_backups
                cleanup_expired_site_backups()
            except Exception:
                app.logger.exception('site backup cleanup failed')
            try:
                from ..services.site_clone import purge_expired_recycle_bin
                purge_expired_recycle_bin()
            except Exception:
                app.logger.exception('site recycle bin cleanup failed')
            try:
                from ..services.site_jobs import cleanup_old_jobs
                cleanup_old_jobs()
            except Exception:
                app.logger.exception('site job cleanup failed')

    # 每天 02:30 清理过期数据
    sched.add_job(cleanup_job, CronTrigger(hour=2, minute=30), id='zhycms_cleanup', replace_existing=True)

    # 任务3（v3.1.3 M8，GitCode issue #3）：浏览量缓存增量周期合并回 DB（~60s）。
    # 多 worker（gunicorn）不启动内置调度器时，由请求内阈值（200 次）兜底触发合并。
    def view_flush_job() -> None:
        with app.app_context():
            try:
                from ..frontend.views import _flush_view_counts
                _flush_view_counts()
            except Exception:
                app.logger.exception('view count flush failed')

    sched.add_job(view_flush_job, IntervalTrigger(seconds=60), id='zhycms_view_flush', replace_existing=True)

    # 任务4：每天 00:30 写入站点资源指标快照（磁盘/文章/浏览量/缓存）
    def site_metrics_job() -> None:
        with app.app_context():
            try:
                from ..services.site_metrics import snapshot_daily
                snapshot_daily()
            except Exception:
                app.logger.exception('site metrics snapshot failed')

    sched.add_job(site_metrics_job, CronTrigger(hour=0, minute=30),
                  id='zhycms_site_metrics', replace_existing=True)

    # 任务5：每天 08:00 巡检站点证书，剩余 10 天内到期时告警
    def ssl_expiry_job() -> None:
        with app.app_context():
            try:
                from ..services.site_ssl import run_daily_check
                run_daily_check()
            except Exception:
                app.logger.exception('ssl expiry check failed')

    sched.add_job(ssl_expiry_job, CronTrigger(hour=8, minute=0),
                  id='zhycms_ssl_expiry', replace_existing=True)

    # 任务6（v3.2.12）：Webhook 到期事件投递（10s），多 worker 下仅领导者执行
    def webhook_delivery_job() -> None:
        with app.app_context():
            try:
                from ..services.webhook import deliver_due_events
                deliver_due_events()
            except Exception:
                app.logger.exception('webhook delivery failed')

    sched.add_job(webhook_delivery_job, IntervalTrigger(seconds=10),
                  id='zhycms_webhook_delivery', replace_existing=True)

    # 备份任务在应用启动 + 每次设置保存时按配置 reschedule
    try:
        from ..models import Setting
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
