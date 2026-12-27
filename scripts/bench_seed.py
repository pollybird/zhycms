#!/usr/bin/env python3
"""压测数据准备：建出可压测的栏目并批量写入已发布文章（v3.4.1）。

用法：
    python scripts/bench_seed.py --articles 20000
    python scripts/bench_seed.py --db-uri sqlite:////tmp/bench/zhycms.db --articles 5000
    python scripts/bench_seed.py --clean --articles 5000

说明：
  - 数据口径与 ``docs/STRESS_TEST_REPORT.md`` 一致：``status=published``、
    正文约 2KB HTML、``sort_order`` 与 ``published_at`` 在全量范围内分散。
  - 幂等：重复执行只把 ``--slug`` 栏目补齐到 ``--articles`` 条，不会重复堆数据；
    ``--clean`` 先删除该栏目下已有的压测文章再重建。
  - 空库首次运行会先执行仓库 bootstrap（默认设置 + 演示数据），并创建压测管理员
    ``bench_admin``（口令随机生成、只打印一次），否则前台会全部 302 到初始化向导。
  - 只在必要时调整设置：页面缓存原为关时置为 on（首页缓存命中口径）、伪静态原为开时
    置为 off（保证 ``/column/<slug>`` 可达）、以及显式传入的 ``--api-token``。
  - 文章只写入 ``--slug`` 指定的栏目，不触碰其它栏目与已有账号。
"""
from __future__ import annotations

import argparse
import os
import re
import secrets
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_ARTICLES = 20000
DEFAULT_SLUG = 'stress-news'
COLUMN_NAME = '压测新闻'
COLUMN_SUMMARY = 'HTTP 压测栏目（scripts/bench_seed.py 生成）'
COLUMN_SORT_ORDER = 10
COLUMN_PAGE_SIZE = 10
# 空库时创建的压测管理员账号名（口令随机生成并打印一次）
BENCH_ADMIN_USERNAME = 'bench_admin'
# 每批 commit 的行数（SQLite/MySQL 上都比较稳）
BATCH_SIZE = 1000
# 每篇正文的段落数（约 2KB HTML）
PARAGRAPHS_PER_ARTICLE = 24
# 每段编号偏移，避免所有文章正文完全相同
PARAGRAPH_OFFSET = 100
# sort_order 分散用的质数（避免与自增 id 同序）
SORT_ORDER_MODULUS = 37
SORT_ORDER_RANGE = 1000
YEAR_SECONDS = 365 * 86400
BODY_TEMPLATE = ('<p>压测正文片段，用于模拟约 2KB 的真实文章 HTML 内容。'
                 '段落编号 {number}。</p>')
SLUG_PATTERN = re.compile(r'^[a-z0-9][a-z0-9-]{0,62}$')
SECRET_IN_URI = re.compile(r'://([^:/@]+):[^@]*@')


def _log(message: str) -> None:
    """统一前缀输出，便于与 app 日志区分。"""
    print(f'[bench_seed] {message}', flush=True)


def mask_uri(uri: str) -> str:
    """隐藏数据库 URI 中的口令后再打印。"""
    return SECRET_IN_URI.sub(r'://\1:***@', uri)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(description='ZhyCMS 压测数据准备（栏目 + 批量文章）')
    parser.add_argument('--articles', type=int, default=DEFAULT_ARTICLES,
                        help=f'压测栏目应有的文章总数，默认 {DEFAULT_ARTICLES}')
    parser.add_argument('--slug', default=DEFAULT_SLUG,
                        help=f'压测栏目 slug，默认 {DEFAULT_SLUG}')
    parser.add_argument('--clean', action='store_true',
                        help='先删除该栏目下已有的压测文章再重建')
    parser.add_argument('--db-uri', default='',
                        help='数据库 URI；默认读 ZHYCMS_DB_URI，否则用仓库默认库')
    parser.add_argument('--verbose', action='store_true',
                        help='打印每批写入进度')
    parser.add_argument('--api-token', default='',
                        help='可选：写入内容 API 令牌，供压测场景 D 使用（仅压测库）')
    args = parser.parse_args(argv)
    if args.articles < 1:
        parser.error('--articles 必须大于 0')
    if not SLUG_PATTERN.match(args.slug):
        parser.error('--slug 只能包含小写字母、数字与连字符（前台 URL 会用到）')
    return args


def ensure_bootstrap(verbose: bool = False) -> bool:
    """空库时执行仓库 bootstrap，返回是否执行过。

    ``generate_demo_data`` 会先清空栏目与文章，因此只在「库里既没有栏目
    也没有文章」时调用，避免误删已有内容。
    """
    from app.extensions import db
    from app.models.article import Article
    from app.models.column import Column
    from app.utils.bootstrap import generate_demo_data, init_default_settings

    if Article.query.first() is not None or Column.query.first() is not None:
        return False
    init_default_settings()
    generate_demo_data('manufacturing')
    db.session.commit()
    if verbose:
        _log('bootstrap 完成：默认设置 + 演示数据')
    return True


def ensure_initialized() -> str:
    """确保站点已初始化（无用户时前台全部 302 到 /admin/setup）。

    返回新建管理员的密码（已存在用户时返回空串），由调用方打印一次。
    """
    from app.models.user import User
    from app.utils.bootstrap import create_admin

    if User.query.filter_by(is_deleted=False).first() is not None:
        return ''
    # 随机口令：不在脚本里硬编码管理员凭据
    password = 'Bench#' + secrets.token_urlsafe(12)
    create_admin(BENCH_ADMIN_USERNAME, password, nickname='压测管理员')
    return password


def ensure_column(slug: str) -> Any:
    """确保压测栏目存在且为可访问的列表栏目，返回该栏目。"""
    from app.extensions import db
    from app.models.column import Column

    column = Column.query.filter_by(slug=slug, site_id=0).first()
    if column is None:
        column = Column(
            site_id=0, name=COLUMN_NAME, slug=slug, type='list',
            page_size=COLUMN_PAGE_SIZE, sort_order=COLUMN_SORT_ORDER,
            is_enabled=True, is_deleted=False, member_only=False,
            summary=COLUMN_SUMMARY,
        )
        db.session.add(column)
        db.session.commit()
        return column
    repaired = False
    if column.is_deleted or not column.is_enabled or column.type != 'list':
        column.is_deleted = False
        column.is_enabled = True
        column.type = 'list'
        repaired = True
    if repaired:
        db.session.commit()
    return column


def count_articles(column_id: int) -> int:
    """统计栏目下已发布的文章数。"""
    from app.models.article import Article
    from app.models.workflow import STATUS_PUBLISHED

    return Article.query.filter_by(
        column_id=column_id, status=STATUS_PUBLISHED, is_deleted=False).count()


def clear_articles(column_id: int) -> int:
    """删除栏目下所有文章，返回删除条数。"""
    from app.extensions import db
    from app.models.article import Article

    removed = Article.query.filter_by(column_id=column_id).delete()
    db.session.commit()
    return int(removed or 0)


def insert_articles(column_id: int, start: int, total: int, verbose: bool = False) -> int:
    """从下标 start 起补齐到 total 条，返回本次写入条数。"""
    from app.extensions import db
    from app.models.article import Article
    from app.models.workflow import STATUS_PUBLISHED

    now = datetime.now()
    rows: list[dict[str, Any]] = []
    inserted = 0
    for index in range(start, total):
        body = ''.join(
            BODY_TEMPLATE.format(number=index * PARAGRAPH_OFFSET + offset)
            for offset in range(PARAGRAPHS_PER_ARTICLE)
        )
        # published_at 均匀铺在最近一年内，避免分页全落在同一时间点
        published = now - timedelta(seconds=int((total - index) * YEAR_SECONDS / total))
        rows.append({
            'site_id': 0,
            'column_id': column_id,
            'title': f'压测文章 {index + 1:05d}：内容列表查询与渲染基准',
            'summary': f'压测文章 {index + 1} 摘要：用于列表页与详情页基准测试。',
            'content': body,
            'content_format': 'html',
            'author': '压测',
            'source': '本站',
            'sort_order': (index * SORT_ORDER_MODULUS) % SORT_ORDER_RANGE,
            'is_enabled': True,
            'is_deleted': False,
            'viewed': 0,
            'status': STATUS_PUBLISHED,
            'published_at': published,
            'created_at': published,
            'updated_at': published,
        })
        if len(rows) >= BATCH_SIZE:
            db.session.bulk_insert_mappings(Article, rows)
            db.session.commit()
            inserted += len(rows)
            rows = []
            if verbose:
                _log(f'已写入 {inserted}/{total - start} 条')
    if rows:
        db.session.bulk_insert_mappings(Article, rows)
        db.session.commit()
        inserted += len(rows)
    return inserted


def first_article_id(column_id: int) -> int | None:
    """取栏目下 id 最小的已发布文章，作为详情页样本。"""
    from app.models.article import Article
    from app.models.workflow import STATUS_PUBLISHED

    article = Article.query.filter_by(
        column_id=column_id, status=STATUS_PUBLISHED, is_deleted=False
    ).order_by(Article.id.asc()).first()
    return int(article.id) if article is not None else None


def self_check(app: Any, paths: list[str], api_token: str = '',
               verbose: bool = False) -> bool:
    """用 Flask test_client 自检前台可达性，返回是否全部通过。"""
    ok = True
    client = app.test_client()
    for path in paths:
        is_api = path.startswith('/api/')
        headers = {'X-API-Token': api_token} if is_api and api_token else {}
        response = client.get(path, headers=headers)
        # 未配置 token 时内容 API 返回 401 属预期（fail-closed），不算失败
        expected = path.startswith('/no-such-page') or (is_api and not api_token)
        passed = response.status_code < 400 or expected
        if verbose or not passed:
            _log(f'[自检] {path} -> {response.status_code} len={len(response.data)}')
        if not passed:
            ok = False
            _log(f'[自检] 失败响应片段：{response.data[:400].decode("utf-8", "ignore")}')
    return ok


def main(argv: list[str] | None = None) -> int:
    """命令行入口。"""
    args = parse_args(argv)
    if args.db_uri:
        os.environ['ZHYCMS_DB_URI'] = args.db_uri
    started = time.time()

    from app.extensions import db
    from app.models.setting import Setting
    from app import create_app

    app = create_app()
    with app.app_context():
        _log(f'数据库: {mask_uri(str(app.config.get("SQLALCHEMY_DATABASE_URI", "")))}')
        try:
            if ensure_bootstrap(args.verbose):
                _log('检测到空库：已写入默认设置与演示数据')
        except Exception as exc:  # 演示数据失败不应阻断压测栏目建设
            db.session.rollback()
            _log(f'警告：bootstrap 失败（{type(exc).__name__}: {exc}），继续建压测栏目')
        admin_password = ensure_initialized()
        if admin_password:
            _log(f'已创建压测管理员 {BENCH_ADMIN_USERNAME} / {admin_password}（口令随机，仅本次打印）')

        column = ensure_column(args.slug)
        if not Setting.get('cache_enable'):
            Setting.set('cache_enable', 'on')
            db.session.commit()
            _log('页面缓存原为关闭，已开启（首页缓存命中场景口径）；'
                 'bench_suite --no-page-cache 可关闭')
        # 前台固定动态 URL：压测场景按 /column/<slug> 取列表页，伪静态会导致 404
        if Setting.get('seo_rewrite_enable') == 'on':
            Setting.set('seo_rewrite_enable', '')
            db.session.commit()
            _log('已关闭伪静态（seo_rewrite_enable=off），保证 /column/<slug> 可达')
        if args.api_token:
            Setting.set('api_token', args.api_token)
            db.session.commit()
            _log('已写入内容 API 令牌（场景 D 使用 --api-token 传入同一值）')

        existing = count_articles(column.id)
        _log(f'栏目 id={column.id} slug={column.slug} 现有已发布文章={existing}')
        if args.clean:
            removed = clear_articles(column.id)
            _log(f'--clean：已删除该栏目文章 {removed} 条')
            existing = 0
        if existing >= args.articles:
            _log(f'现有 {existing} 条已满足目标 {args.articles}，跳过写入'
                 '（需要重建请加 --clean）')
        else:
            write_started = time.time()
            inserted = insert_articles(column.id, existing, args.articles, args.verbose)
            _log(f'本次写入 {inserted} 条，耗时 {time.time() - write_started:.2f}s')

        final_count = count_articles(column.id)
        article_id = first_article_id(column.id)
        elapsed = time.time() - started
        _log(f'完成：栏目已发布文章 {final_count} 条，总耗时 {elapsed:.2f}s')

        list_path = f'/column/{column.slug}'
        paths = ['/', f'{list_path}?page=2', '/api/v1/columns', '/no-such-page-404']
        if article_id is not None:
            paths.insert(2, f'{list_path}/article/{article_id}')
        passed = self_check(app, paths, args.api_token, args.verbose)

        _log(f'栏目 URL: {list_path}')
        _log(f'列表第 2 页: {list_path}?page=2')
        if article_id is not None:
            _log(f'文章详情 URL: {list_path}/article/{article_id}')
        _log('提示：场景 D（/api/v1/columns）需要 token；先在本脚本加 --api-token 写入，'
             '再用 bench_suite --api-token 传同一值（未配置时接口返回 401）')
        return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
