#!/usr/bin/env python3
"""轻量 HTTP 压测客户端（标准库实现，v3.4.1）。

与 ``scripts/bench_http.py``（requests 版）的差异：
  - 只用标准库 ``http.client`` + ``ThreadPoolExecutor``，不引入任何第三方依赖；
  - 每个工作线程复用 keep-alive 连接（按主机分组），更接近真实连接复用；
  - 支持多个 URL 轮询，错误按「HTTP ≥400」与「连接/协议异常」分别统计。

用法：
    python scripts/bench_loadgen.py --url http://127.0.0.1:5055/ \
        --concurrency 10 --duration 20 --warmup 3
    python scripts/bench_loadgen.py \
        --url http://127.0.0.1:5055/ \
        --url 'http://127.0.0.1:5055/column/stress-news?page=2' \
        --concurrency 50 --duration 20 --json /tmp/bench.json

输出指标：总请求 / 成功 / 错误 / 错误率、QPS（不计预热）、mean/p50/p95/p99（ms）、
错误样例（HTTP ≥400 与异常分开）。
"""
from __future__ import annotations

import argparse
import http.client
import json
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

DEFAULT_CONCURRENCY = 10
DEFAULT_DURATION = 20.0
DEFAULT_WARMUP = 3.0
DEFAULT_TIMEOUT = 30.0
# 错误样例保留条数（每类）
ERROR_SAMPLES_LIMIT = 5
# HTTP 状态码达到该值即计为错误（与 docs/STRESS_TEST_REPORT.md 口径一致）
HTTP_ERROR_THRESHOLD = 400


@dataclass(frozen=True)
class Target:
    """已解析的目标 URL（连接复用所需的最小信息）。"""

    scheme: str
    host: str
    port: int
    path: str

    @property
    def key(self) -> tuple[str, str, int]:
        """同一连接的复用键：协议 + 主机 + 端口。"""
        return (self.scheme, self.host, self.port)


@dataclass
class BenchConfig:
    """一轮压测的输入参数。"""

    urls: list[str]
    concurrency: int = DEFAULT_CONCURRENCY
    duration: float = DEFAULT_DURATION
    warmup: float = DEFAULT_WARMUP
    timeout: float = DEFAULT_TIMEOUT
    headers: dict[str, str] = field(default_factory=dict)


def parse_target(url: str) -> Target:
    """把 URL 解析为 :class:`Target`，非法 URL 抛 ValueError。"""
    parts = urlsplit(url)
    if parts.scheme not in ('http', 'https'):
        raise ValueError(f'仅支持 http/https：{url}')
    if not parts.hostname:
        raise ValueError(f'URL 缺少主机名：{url}')
    path = parts.path or '/'
    if parts.query:
        path = f'{path}?{parts.query}'
    port = parts.port or (443 if parts.scheme == 'https' else 80)
    return Target(parts.scheme, parts.hostname, port, path)


def select_url(targets: list[Target], index: int) -> Target:
    """多 URL 轮询：第 index 次请求对应的目标（按列表循环）。"""
    return targets[index % len(targets)]


def percentile(ordered: list[float], ratio: float) -> float:
    """取已升序排列样本的 ratio 分位（线性取整，空列表返回 0）。"""
    if not ordered:
        return 0.0
    idx = min(len(ordered) - 1, max(0, int(round((len(ordered) - 1) * ratio))))
    return ordered[idx]


def parse_headers(raw_headers: list[str]) -> dict[str, str]:
    """解析 ``--header "Key: Value"`` 形式的参数（无冒号的忽略）。"""
    headers: dict[str, str] = {}
    for raw in raw_headers:
        if ':' not in raw:
            continue
        key, value = raw.split(':', 1)
        key = key.strip()
        if key:
            headers[key] = value.strip()
    return headers


def _new_connection(target: Target, timeout: float) -> http.client.HTTPConnection:
    """按目标协议建立新连接（keep-alive 由调用方保持）。"""
    if target.scheme == 'https':
        return http.client.HTTPSConnection(target.host, target.port, timeout=timeout)
    return http.client.HTTPConnection(target.host, target.port, timeout=timeout)


def _worker(
    targets: list[Target],
    headers: dict[str, str],
    timeout: float,
    deadline: float,
) -> tuple[list[float], dict[str, int], list[str], list[str]]:
    """单个工作线程：在 deadline 前尽量多的发请求，返回本线程样本。"""
    connections: dict[tuple[str, str, int], http.client.HTTPConnection] = {}
    latencies: list[float] = []
    codes: dict[str, int] = {}
    http_errors: list[str] = []
    exc_errors: list[str] = []
    index = 0
    while time.monotonic() < deadline:
        target = select_url(targets, index)
        index += 1
        connection = connections.get(target.key)
        if connection is None:
            connection = _new_connection(target, timeout)
            connections[target.key] = connection
        started = time.perf_counter()
        try:
            connection.request('GET', target.path, headers=headers)
            response = connection.getresponse()
            response.read()
        except (OSError, http.client.HTTPException) as exc:
            latencies.append(time.perf_counter() - started)
            name = type(exc).__name__
            codes[name] = codes.get(name, 0) + 1
            if len(exc_errors) < ERROR_SAMPLES_LIMIT:
                exc_errors.append(f'{name}: {exc} ({target.path})')
            # 连接可能已半关闭，丢弃后下次重建
            connection.close()
            connections.pop(target.key, None)
            continue
        latencies.append(time.perf_counter() - started)
        status = str(response.status)
        codes[status] = codes.get(status, 0) + 1
        if response.status >= HTTP_ERROR_THRESHOLD and len(http_errors) < ERROR_SAMPLES_LIMIT:
            http_errors.append(f'HTTP {response.status} {target.path}')
        if response.will_close:
            connection.close()
            connections.pop(target.key, None)
    for connection in connections.values():
        connection.close()
    return latencies, codes, http_errors, exc_errors


def _run_phase(
    targets: list[Target],
    headers: dict[str, str],
    timeout: float,
    concurrency: int,
    duration: float,
) -> tuple[list[float], dict[str, int], list[str], list[str]]:
    """按并发跑一个阶段（预热或正式），聚合各线程样本。"""
    deadline = time.monotonic() + duration
    latencies: list[float] = []
    codes: dict[str, int] = {}
    http_errors: list[str] = []
    exc_errors: list[str] = []
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [
            pool.submit(_worker, targets, headers, timeout, deadline)
            for _ in range(concurrency)
        ]
        for future in futures:
            worker_latencies, worker_codes, worker_http, worker_exc = future.result()
            latencies.extend(worker_latencies)
            for code, count in worker_codes.items():
                codes[code] = codes.get(code, 0) + count
            for sample in worker_http:
                if len(http_errors) < ERROR_SAMPLES_LIMIT:
                    http_errors.append(sample)
            for sample in worker_exc:
                if len(exc_errors) < ERROR_SAMPLES_LIMIT:
                    exc_errors.append(sample)
    return latencies, codes, http_errors, exc_errors


def summarize(
    latencies: list[float],
    codes: dict[str, int],
    http_errors: list[str],
    exc_errors: list[str],
    wall: float,
) -> dict[str, Any]:
    """把原始样本汇总为指标字典（延迟单位 ms）。"""
    latencies.sort()
    total = len(latencies)
    ok = sum(count for code, count in codes.items() if code[:1] in ('2', '3'))
    errors = total - ok
    return {
        'requests': total,
        'ok': ok,
        'errors': errors,
        'error_rate_pct': round(errors * 100.0 / total, 3) if total else 0.0,
        'qps': round(total / wall, 2) if wall > 0 else 0.0,
        'mean_ms': round(statistics.fmean(latencies) * 1000, 2) if latencies else 0.0,
        'p50_ms': round(percentile(latencies, 0.50) * 1000, 2),
        'p95_ms': round(percentile(latencies, 0.95) * 1000, 2),
        'p99_ms': round(percentile(latencies, 0.99) * 1000, 2),
        'max_ms': round(latencies[-1] * 1000, 2) if latencies else 0.0,
        'duration_s': round(wall, 2),
        'status_codes': dict(sorted(codes.items(), key=lambda item: -item[1])),
        'error_samples': {'http': http_errors, 'exception': exc_errors},
    }


def run_bench(config: BenchConfig) -> dict[str, Any]:
    """执行一轮压测：先预热（不计入指标），再统计正式阶段。"""
    targets = [parse_target(url) for url in config.urls]
    if not targets:
        raise ValueError('至少需要一个 --url')
    if config.warmup > 0:
        _run_phase(targets, config.headers, config.timeout,
                   config.concurrency, config.warmup)
    started = time.monotonic()
    latencies, codes, http_errors, exc_errors = _run_phase(
        targets, config.headers, config.timeout, config.concurrency, config.duration)
    wall = time.monotonic() - started
    result = summarize(latencies, codes, http_errors, exc_errors, wall)
    result.update({
        'urls': config.urls,
        'concurrency': config.concurrency,
        'warmup_s': config.warmup,
        'timeout_s': config.timeout,
    })
    return result


def format_line(result: dict[str, Any], label: str = '') -> str:
    """把指标字典格式化为单行摘要（Markdown 表格与终端共用）。"""
    return (
        f"{label or ','.join(result.get('urls', []))} "
        f"c={result['concurrency']} 请求={result['requests']} 成功={result['ok']} "
        f"错误={result['errors']}({result['error_rate_pct']}%) QPS={result['qps']} "
        f"mean={result['mean_ms']}ms p50={result['p50_ms']} p95={result['p95_ms']} "
        f"p99={result['p99_ms']} 状态码={result['status_codes']}"
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(description='ZhyCMS HTTP 压测客户端（标准库实现）')
    parser.add_argument('--url', action='append', default=[], required=True,
                        help='目标 URL，可重复（多 URL 轮询）')
    parser.add_argument('--concurrency', type=int, default=DEFAULT_CONCURRENCY,
                        help=f'并发线程数，默认 {DEFAULT_CONCURRENCY}')
    parser.add_argument('--duration', type=float, default=DEFAULT_DURATION,
                        help=f'正式压测时长（秒），默认 {DEFAULT_DURATION}')
    parser.add_argument('--warmup', type=float, default=DEFAULT_WARMUP,
                        help=f'预热时长（秒，不计入指标），默认 {DEFAULT_WARMUP}')
    parser.add_argument('--timeout', type=float, default=DEFAULT_TIMEOUT,
                        help=f'单请求超时（秒），默认 {DEFAULT_TIMEOUT}')
    parser.add_argument('--header', action='append', default=[],
                        help='附加请求头，格式 "Key: Value"，可重复')
    parser.add_argument('--json', default='', help='把指标写入该 JSON 文件')
    args = parser.parse_args(argv)
    if args.concurrency < 1:
        parser.error('--concurrency 必须大于等于 1')
    if args.duration <= 0:
        parser.error('--duration 必须大于 0')
    if args.warmup < 0:
        parser.error('--warmup 不能为负数')
    return args


def main(argv: list[str] | None = None) -> int:
    """命令行入口。"""
    args = parse_args(argv)
    config = BenchConfig(
        urls=list(args.url),
        concurrency=args.concurrency,
        duration=args.duration,
        warmup=args.warmup,
        timeout=args.timeout,
        headers=parse_headers(args.header),
    )
    result = run_bench(config)
    print(format_line(result), flush=True)
    samples = result['error_samples']
    if samples['http']:
        print('错误样例（HTTP ≥400）:', '; '.join(samples['http']), flush=True)
    if samples['exception']:
        print('错误样例（连接异常）:', '; '.join(samples['exception']), flush=True)
    if args.json:
        with open(args.json, 'w', encoding='utf-8') as handle:
            json.dump(result, handle, ensure_ascii=False, indent=2)
        print(f'指标已写入 {args.json}', flush=True)
    return 0 if result['requests'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
