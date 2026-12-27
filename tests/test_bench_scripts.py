"""压测脚本的纯函数单测（无需真实服务器，v3.4.1）。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import bench_loadgen  # noqa: E402
import bench_suite  # noqa: E402


def test_percentile_and_summarize_separates_errors() -> None:
    """分位计算与错误分类：≥400 计入 HTTP 错误，异常单独计数。"""
    ordered = [0.01, 0.02, 0.03, 0.04, 0.05]
    assert bench_loadgen.percentile(ordered, 0.0) == 0.01
    assert bench_loadgen.percentile(ordered, 0.5) == 0.03
    assert bench_loadgen.percentile(ordered, 1.0) == 0.05
    assert bench_loadgen.percentile([], 0.95) == 0.0

    codes = {'200': 8, '404': 1, 'TimeoutError': 1}
    result = bench_loadgen.summarize(
        [0.01] * 9 + [2.0], codes,
        ['HTTP 404 /no-such-page-404'], ['TimeoutError: timed out'], wall=2.0)
    assert result['requests'] == 10
    assert result['ok'] == 8
    assert result['errors'] == 2
    assert result['error_rate_pct'] == 20.0
    assert result['qps'] == 5.0
    assert result['p99_ms'] == 2000.0
    assert result['error_samples']['http'] == ['HTTP 404 /no-such-page-404']
    assert result['error_samples']['exception'] == ['TimeoutError: timed out']


def test_parse_target_and_round_robin() -> None:
    """URL 解析与多 URL 轮询分配。"""
    first = bench_loadgen.parse_target('http://127.0.0.1:5055/column/stress-news?page=2')
    second = bench_loadgen.parse_target('https://example.com/')
    assert (first.scheme, first.host, first.port) == ('http', '127.0.0.1', 5055)
    assert first.path == '/column/stress-news?page=2'
    assert (second.port, second.path) == (443, '/')
    assert first.key != second.key

    targets = [first, second]
    picked = [bench_loadgen.select_url(targets, index) for index in range(5)]
    assert picked == [first, second, first, second, first]


def test_parse_headers_ignores_malformed() -> None:
    """--header 解析：正常项生效，缺少冒号的项被忽略。"""
    headers = bench_loadgen.parse_headers(['X-API-Token: abc', 'BadHeader', 'A:1:2'])
    assert headers == {'X-API-Token': 'abc', 'A': '1:2'}


def test_parse_concurrency_and_scenarios() -> None:
    """并发档位与场景列表解析，含非法输入报错。"""
    assert bench_suite.parse_concurrency('10, 50,10') == [10, 50]
    assert bench_suite.parse_scenarios('A,b , F') == ['a', 'b', 'f']
    for bad in ('', '0', 'x'):
        try:
            bench_suite.parse_concurrency(bad)
        except ValueError:
            continue
        raise AssertionError(f'--concurrency 应拒绝 {bad!r}')
    try:
        bench_suite.parse_scenarios('a,z')
    except ValueError:
        return
    raise AssertionError('--scenarios 应拒绝未知场景代码')


def test_extract_static_css_and_article_id() -> None:
    """从首页 HTML 取 CSS、从列表页 HTML 取文章 id。"""
    homepage = ('<html><head><link rel="stylesheet" '
                'href="/static/vendor/bootstrap/5.3.9/css/bootstrap.min.css">'
                '</head></html>')
    assert bench_suite.extract_static_css(homepage) == (
        '/static/vendor/bootstrap/5.3.9/css/bootstrap.min.css')
    assert bench_suite.extract_static_css('<html></html>') is None

    listing = ('<a href="/column/stress-news/article/12345">压测文章</a>'
               '<a href="/column/stress-news/article/12346">压测文章</a>')
    assert bench_suite.extract_article_id(listing, 'stress-news') == 12345
    assert bench_suite.extract_article_id(listing, 'other-news') is None
