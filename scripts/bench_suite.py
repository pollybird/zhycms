#!/usr/bin/env python3
"""压测场景编排（v3.4.1）：A–F 六场景 × 并发矩阵，输出 Markdown 表格 + JSON。

场景口径与 ``docs/STRESS_TEST_REPORT.md`` 一致：
  A 首页 ``/``（缓存命中路径）
  B 栏目列表 ``/column/<slug>?page=2``
  C 文章详情 ``/column/<slug>/article/<id>``（id 自动从列表页解析）
  D 只读 API ``/api/v1/columns``（需 ``--api-token``，未配置时接口返回 401）
  E 静态资源（自动从首页 HTML 解析真实 ``/static/...css``）
  F 404 路径 ``/no-such-page-404``

用法：
    python scripts/bench_suite.py
    python scripts/bench_suite.py --concurrency 10 --duration 5 --warmup 2
    python scripts/bench_suite.py --scenarios a,b --no-page-cache --json bench.json

本脚本**不**启动/停止 gunicorn 与 Redis（服务由文档中的命令启动），只在开始时做一次
连通性检查；``--no-page-cache`` 会临时把 ``cache_enable`` 置空（等价于临时 toggle
脚本），结束时恢复原值，因此它需要与目标服务使用同一个数据库（``ZHYCMS_DB_URI``）。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
ROOT = SCRIPTS_DIR.parent
for _path in (str(ROOT), str(SCRIPTS_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import bench_loadgen  # noqa: E402  同目录的标准库压测客户端
import bench_seed  # noqa: E402  复用 mask_uri（避免口令进日志）

DEFAULT_BASE_URL = 'http://127.0.0.1:5055'
DEFAULT_SLUG = 'stress-news'
DEFAULT_CONCURRENCY = '10,50'
DEFAULT_DURATION = 20.0
DEFAULT_WARMUP = 3.0
DEFAULT_TIMEOUT = 30.0
DEFAULT_SCENARIOS = 'a,b,c,d,e,f'
DEFAULT_OUTPUT = './bench_report.md'
API_TOKEN_ENV = 'ZHYCMS_BENCH_API_TOKEN'
HEALTH_PATH = '/healthz'
NOT_FOUND_PATH = '/no-such-page-404'
API_COLUMNS_PATH = '/api/v1/columns'
STATIC_CSS_PATTERN = re.compile(r'(?:href|src)=["\'](/static/[^"\'?#]+\.css)')
ARTICLE_PATTERN_TEMPLATE = r'/column/{slug}/article/(\d+)'
REQUEST_TIMEOUT = 10.0
# 连通性检查的重试次数与间隔（秒），给 gunicorn 冷启动留余量
READY_RETRIES = 3
READY_INTERVAL = 1.0

SCENARIO_TITLES = {
    'a': 'A 首页',
    'b': 'B 栏目列表',
    'c': 'C 文章详情',
    'd': 'D 只读 API',
    'e': 'E 静态 CSS',
    'f': 'F 404',
}


@dataclass
class Scenario:
    """一个压测场景：代码、名称、URL 与请求头。"""

    code: str
    name: str
    path: str
    headers: dict[str, str] = field(default_factory=dict)
    note: str = ''


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(description='ZhyCMS 压测场景编排（A–F）')
    parser.add_argument('--base-url', default=DEFAULT_BASE_URL,
                        help=f'服务地址，默认 {DEFAULT_BASE_URL}')
    parser.add_argument('--slug', default=DEFAULT_SLUG,
                        help=f'压测栏目 slug，默认 {DEFAULT_SLUG}')
    parser.add_argument('--article-id', type=int, default=0,
                        help='文章详情场景 id，默认从列表页 HTML 自动解析')
    parser.add_argument('--concurrency', default=DEFAULT_CONCURRENCY,
                        help=f'并发档位（逗号分隔），默认 {DEFAULT_CONCURRENCY}')
    parser.add_argument('--duration', type=float, default=DEFAULT_DURATION,
                        help=f'每档正式压测时长（秒），默认 {DEFAULT_DURATION}')
    parser.add_argument('--warmup', type=float, default=DEFAULT_WARMUP,
                        help=f'每档预热时长（秒，不计入指标），默认 {DEFAULT_WARMUP}')
    parser.add_argument('--timeout', type=float, default=DEFAULT_TIMEOUT,
                        help=f'单请求超时（秒），默认 {DEFAULT_TIMEOUT}')
    parser.add_argument('--scenarios', default=DEFAULT_SCENARIOS,
                        help=f'要执行的场景，逗号分隔，默认 {DEFAULT_SCENARIOS}')
    parser.add_argument('--output', default=DEFAULT_OUTPUT,
                        help=f'Markdown 报告路径，默认 {DEFAULT_OUTPUT}')
    parser.add_argument('--json', default='',
                        help='指标 JSON 输出路径（默认不写）')
    parser.add_argument('--api-token', default=os.environ.get(API_TOKEN_ENV, ''),
                        help=f'场景 D 的 X-API-Token，默认读环境变量 {API_TOKEN_ENV}')
    parser.add_argument('--no-page-cache', action='store_true',
                        help='压测期间临时关闭页面缓存（复现报告中 B/C 的缓存关闭口径），结束后恢复')
    args = parser.parse_args(argv)
    args.base_url = args.base_url.rstrip('/')
    if not args.base_url.startswith(('http://', 'https://')):
        parser.error('--base-url 需以 http:// 或 https:// 开头')
    try:
        args.concurrency = parse_concurrency(args.concurrency)
    except ValueError as exc:
        parser.error(str(exc))
    try:
        args.scenarios = parse_scenarios(args.scenarios)
    except ValueError as exc:
        parser.error(str(exc))
    if args.duration <= 0:
        parser.error('--duration 必须大于 0')
    if args.warmup < 0:
        parser.error('--warmup 不能为负数')
    return args


def parse_concurrency(text: str) -> list[int]:
    """把 ``10,50`` 解析为 ``[10, 50]``（去重保序）。"""
    values: list[int] = []
    for raw in str(text).split(','):
        raw = raw.strip()
        if not raw:
            continue
        try:
            value = int(raw)
        except ValueError as exc:
            raise ValueError(f'--concurrency 含非法数值：{raw}') from exc
        if value < 1:
            raise ValueError(f'--concurrency 必须大于等于 1：{raw}')
        if value not in values:
            values.append(value)
    if not values:
        raise ValueError('--concurrency 不能为空')
    return values


def parse_scenarios(text: str) -> list[str]:
    """把 ``a,b,c`` 解析为小写场景代码列表（去重保序）。"""
    values: list[str] = []
    for raw in str(text).split(','):
        code = raw.strip().lower()
        if not code:
            continue
        if code not in SCENARIO_TITLES:
            raise ValueError(f'未知场景代码：{code}（可选 a–f）')
        if code not in values:
            values.append(code)
    if not values:
        raise ValueError('--scenarios 不能为空')
    return values


def extract_static_css(html: str) -> str | None:
    """从首页 HTML 中解析第一个 ``/static/*.css`` 路径。"""
    match = STATIC_CSS_PATTERN.search(html)
    return match.group(1) if match else None


def extract_article_id(html: str, slug: str) -> int | None:
    """从栏目列表页 HTML 中解析一篇文章 id。"""
    pattern = re.compile(ARTICLE_PATTERN_TEMPLATE.format(slug=re.escape(slug)))
    match = pattern.search(html)
    return int(match.group(1)) if match else None


def fetch(url: str, headers: dict[str, str] | None = None,
          timeout: float = REQUEST_TIMEOUT) -> tuple[int, str]:
    """GET 一个 URL，返回 (状态码, 文本)；网络异常向上抛出。"""
    request = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        charset = response.headers.get_content_charset() or 'utf-8'
        return response.status, response.read().decode(charset, 'replace')


def check_ready(base_url: str) -> None:
    """连通性检查：失败时给出可操作的报错并退出。"""
    last_error = ''
    for attempt in range(READY_RETRIES):
        try:
            status, _ = fetch(base_url + HEALTH_PATH, timeout=REQUEST_TIMEOUT)
            if status < 400:
                return
            last_error = f'{HEALTH_PATH} 返回 {status}'
        except (urllib.error.URLError, OSError, ValueError) as exc:
            last_error = f'{type(exc).__name__}: {exc}'
        if attempt + 1 < READY_RETRIES:
            time.sleep(READY_INTERVAL)
    print(f'[bench_suite] 无法连接 {base_url}（{last_error}）。'
          '请先按 docs/STRESS_TEST_REPORT.md「八、复现步骤」启动 gunicorn，'
          '并用 --base-url 指定正确地址。', file=sys.stderr, flush=True)
    raise SystemExit(2)


def build_scenarios(base_url: str, slug: str, article_id: int | None,
                    static_path: str | None,
                    api_token: str) -> dict[str, Scenario]:
    """按报告口径构造 A–F 六个场景（缺素材时跳过对应场景）。"""
    list_path = f'/column/{slug}'
    scenarios = {
        'a': Scenario('a', SCENARIO_TITLES['a'], '/', note='首页（缓存命中路径）'),
        'b': Scenario('b', SCENARIO_TITLES['b'], f'{list_path}?page=2',
                      note='列表第 2 页（分页查询 + 渲染）'),
        'd': Scenario('d', SCENARIO_TITLES['d'], API_COLUMNS_PATH,
                      headers={'X-API-Token': api_token} if api_token else {},
                      note='只读 API' if api_token else '只读 API（未带 token，预期 401）'),
        'f': Scenario('f', SCENARIO_TITLES['f'], NOT_FOUND_PATH, note='404 路径'),
    }
    if article_id is not None:
        scenarios['c'] = Scenario(
            'c', SCENARIO_TITLES['c'], f'{list_path}/article/{article_id}',
            note=f'文章详情 id={article_id}')
    if static_path:
        scenarios['e'] = Scenario('e', SCENARIO_TITLES['e'], static_path,
                                  note='首页引用的 CSS（Flask send_file）')
    for scenario in scenarios.values():
        scenario.path = base_url + scenario.path
    return scenarios


def _load_app() -> Any:
    """惰性创建 Flask app（仅在需要改设置时使用）。"""
    from app import create_app

    return create_app()


class SettingToggle:
    """临时改写站点设置（等价于压测期间的 toggle 脚本），退出时恢复原值。"""

    def __init__(self, updates: dict[str, str]) -> None:
        self.updates = updates
        self.originals: dict[str, str] = {}
        self.app: Any = None

    def __enter__(self) -> SettingToggle:
        from app.extensions import db
        from app.models.setting import Setting

        self.app = _load_app()
        self.app.app_context().push()
        for key in self.updates:
            self.originals[key] = Setting.get(key) or ''
        for key, value in self.updates.items():
            Setting.set(key, value)
        db.session.commit()
        uri = bench_seed.mask_uri(str(self.app.config.get('SQLALCHEMY_DATABASE_URI', '')))
        print(f'[bench_suite] 已临时修改设置：{self.updates}（作用于 {uri}，'
              '需与目标服务同库才会生效）', flush=True)
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> bool:
        from app.extensions import db
        from app.models.setting import Setting

        for key, value in self.originals.items():
            Setting.set(key, value)
        db.session.commit()
        print(f'[bench_suite] 已恢复设置：{self.originals}', flush=True)
        return False


def run_suite(args: argparse.Namespace, scenarios: dict[str, Scenario]) -> list[dict[str, Any]]:
    """按场景 × 并发展开压测，返回每条测量的指标。"""
    results: list[dict[str, Any]] = []
    for code in args.scenarios:
        scenario = scenarios.get(code)
        if scenario is None:
            print(f'[bench_suite] 跳过场景 {code.upper()}：缺少所需素材', flush=True)
            continue
        for concurrency in args.concurrency:
            config = bench_loadgen.BenchConfig(
                urls=[scenario.path],
                concurrency=concurrency,
                duration=args.duration,
                warmup=args.warmup,
                timeout=args.timeout,
                headers=dict(scenario.headers),
            )
            result = bench_loadgen.run_bench(config)
            result.update({
                'scenario': scenario.code,
                'scenario_name': scenario.name,
                'path': scenario.path,
                'note': scenario.note,
            })
            results.append(result)
            print(bench_loadgen.format_line(result, label=scenario.name), flush=True)
    return results


def render_markdown(results: list[dict[str, Any]], args: argparse.Namespace) -> str:
    """把测量结果渲染为 Markdown 表格（含元信息）。"""
    lines = [
        '# ZhyCMS 压测结果（scripts/bench_suite.py）',
        '',
        f'- 生成时间：{datetime.now().strftime("%Y-%m-%d %H:%M:%S")}',
        f'- 服务地址：{args.base_url}',
        f'- 压测栏目：{args.slug}；文章 id：{args.article_id or "自动解析"}',
        f'- 每档时长：{args.duration}s（预热 {args.warmup}s 不计入）；'
        f'并发：{",".join(str(c) for c in args.concurrency)}',
        f'- 页面缓存：{"压测期间关闭（--no-page-cache）" if args.no_page_cache else "沿用服务端配置"}',
        '',
        '| 场景 | 并发 | 请求数 | QPS | mean(ms) | p50(ms) | p95(ms) | p99(ms) | 错误率 | 5xx | 状态码 |',
        '| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |',
    ]
    for result in results:
        five_xx = sum(
            count for code, count in result['status_codes'].items()
            if code.startswith('5')
        )
        lines.append(
            f"| {result['scenario_name']} | {result['concurrency']} | {result['requests']} "
            f"| {result['qps']} | {result['mean_ms']} | {result['p50_ms']} "
            f"| {result['p95_ms']} | {result['p99_ms']} "
            f"| {result['error_rate_pct']}% | {five_xx} "
            f"| {json.dumps(result['status_codes'], ensure_ascii=False)} |"
        )
    lines.extend([
        '',
        '> 错误率按「HTTP ≥400 即错误」统计，因此 F 场景（404）与未带 token 的 D 场景'
        '错误率为预期值；请以 5xx 列与错误样例判断真实故障。',
        '',
    ])
    return '\n'.join(lines)


def write_outputs(results: list[dict[str, Any]], args: argparse.Namespace) -> None:
    """写出 Markdown 与可选的 JSON 指标文件。"""
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render_markdown(results, args), encoding='utf-8')
    print(f'[bench_suite] Markdown 报告已写入 {output}', flush=True)
    if args.json:
        payload = {
            'generated_at': datetime.now().isoformat(timespec='seconds'),
            'base_url': args.base_url,
            'slug': args.slug,
            'article_id': args.article_id,
            'duration_s': args.duration,
            'warmup_s': args.warmup,
            'no_page_cache': args.no_page_cache,
            'concurrency': args.concurrency,
            'results': results,
        }
        json_path = Path(args.json)
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                             encoding='utf-8')
        print(f'[bench_suite] JSON 指标已写入 {json_path}', flush=True)


def main(argv: list[str] | None = None) -> int:
    """命令行入口。"""
    args = parse_args(argv)
    check_ready(args.base_url)

    homepage_status, homepage_html = fetch(args.base_url + '/', timeout=REQUEST_TIMEOUT)
    if homepage_status >= 400:
        print(f'[bench_suite] 警告：首页返回 {homepage_status}，场景 A/E 结果可能失真',
              flush=True)
    static_path = extract_static_css(homepage_html)
    if static_path is None:
        print('[bench_suite] 警告：首页 HTML 未解析到 /static/*.css，跳过场景 E', flush=True)

    article_id = args.article_id or None
    if article_id is None:
        list_url = f'{args.base_url}/column/{args.slug}?page=2'
        try:
            _, list_html = fetch(list_url, timeout=REQUEST_TIMEOUT)
            article_id = extract_article_id(list_html, args.slug)
        except (urllib.error.URLError, OSError) as exc:
            print(f'[bench_suite] 警告：列表页抓取失败（{type(exc).__name__}: {exc}）',
                  flush=True)
        if article_id is None:
            print('[bench_suite] 警告：未能自动解析文章 id，'
                  '跳过场景 C（可用 --article-id 指定）', flush=True)

    scenarios = build_scenarios(args.base_url, args.slug, article_id,
                                static_path, args.api_token)
    args.article_id = article_id or 0

    if args.no_page_cache:
        with SettingToggle({'cache_enable': ''}):
            results = run_suite(args, scenarios)
    else:
        results = run_suite(args, scenarios)

    write_outputs(results, args)
    total_5xx = sum(
        count for result in results
        for code, count in result['status_codes'].items() if code.startswith('5')
    )
    print(f'[bench_suite] 完成：{len(results)} 条测量，5xx 合计 {total_5xx}', flush=True)
    return 0 if total_5xx == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
