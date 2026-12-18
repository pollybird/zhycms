"""后台 URL 前缀动态切换（Jinja url_for 包装与 URL rule 动态注册）。"""
from __future__ import annotations

import re
from typing import Any

from flask import Flask, url_for


def _patch_jinja_url_for(app: Flask) -> None:
    """把 Jinja 全局的 url_for 对 admin / admin_auth endpoint 自动替换为最新前缀。"""
    from ..utils.admin_prefix import load_admin_prefix

    original: Any = app.jinja_env.globals.get('url_for') or url_for

    def patched_url_for(endpoint: str, **values: Any) -> str:
        url = original(endpoint, **values)
        if endpoint and (endpoint.startswith('admin.') or endpoint.startswith('admin_auth.')):
            current_prefix = load_admin_prefix()
            # 匹配启动时注册的旧前缀，替换成当前配置中的前缀
            url = re.sub(r'^/(?:[a-zA-Z0-9_-]{2,32})/', f'/{current_prefix}/', url, count=1)
        return url

    # 只在第一次调用 url_for 时做前缀替换（懒替换）
    app.jinja_env.globals['url_for'] = patched_url_for

    # 同时 patch flask.url_for 在 Python 代码里的调用
    import flask as _flask
    _orig_build_url = _flask.url_for

    def python_url_for(endpoint: str, **values: Any) -> str:
        url = _orig_build_url(endpoint, **values)
        if endpoint and (endpoint.startswith('admin.') or endpoint.startswith('admin_auth.')):
            current_prefix = load_admin_prefix()
            url = re.sub(r'^/(?:[a-zA-Z0-9_-]{2,32})/', f'/{current_prefix}/', url, count=1)
        return url

    # 不 patch 全局 flask.url_for（会影响其他 blueprint），而是提供工具函数 admin_url_for
    app.config['_patched_admin_url'] = True


def admin_url_for(endpoint: str, **values: Any) -> str:
    """在 Python 视图代码中使用，生成带最新前缀的后台 URL。"""
    from flask import url_for as _url_for
    from ..utils.admin_prefix import load_admin_prefix
    url = _url_for(endpoint, **values)
    if endpoint.startswith('admin.') or endpoint.startswith('admin_auth.'):
        current_prefix = load_admin_prefix()
        url = re.sub(r'^/(?:[a-zA-Z0-9_-]{2,32})/', f'/{current_prefix}/', url, count=1)
    return url


def _register_dynamic_admin_rules(app: Flask, target_prefix: str | None = None) -> None:
    """当后台 prefix 变更后：为新前缀补充 URL rule，并移除旧前缀 rule，使地址即时切换。

    规则：
    1. 找出「当前 url_map 下 admin.* / admin_auth.* 的 rule 所使用的前缀集合」；
       如果 target_prefix 已经存在，仍然会清理其他非 target 前缀。
    2. 把所有非 target_prefix 的 admin 规则移除，仅保留一个活动前缀；
       若目标前缀不是启动默认前缀，则新增目标前缀下的 rule（等价注册）。
    """
    from ..utils.admin_prefix import load_admin_prefix, DEFAULT_PREFIX
    if target_prefix is None:
        target_prefix = load_admin_prefix()

    admin_rules = [
        r for r in list(app.url_map.iter_rules())
        if r.endpoint not in (None, 'static')
        and (r.endpoint.startswith('admin.') or r.endpoint.startswith('admin_auth.'))
    ]

    # 识别启动时（原始）前缀：取第一个合法目录段且为 admin rules 中最常见的目录段
    prefix_hist: dict[str, int] = {}
    for r in admin_rules:
        parts = r.rule.strip('/').split('/')
        if not parts:
            continue
        cand = parts[0]
        if cand and re.match(r'^[a-zA-Z0-9_-]{2,32}$', cand):
            prefix_hist[cand] = prefix_hist.get(cand, 0) + 1
    base_prefix = max(prefix_hist, key=lambda k: prefix_hist[k]) if prefix_hist else DEFAULT_PREFIX

    # 缓存基准前缀下的原始 rule：后续按 target_prefix 做等价重建时使用
    base_template_rules = [
        r for r in admin_rules
        if r.rule == f'/{base_prefix}' or r.rule.startswith(f'/{base_prefix}/')
    ]

    # 移除现有 prefix_hist 中**不等于 target_prefix** 的所有 admin rule（保证唯一性）
    active_prefixes = set(prefix_hist.keys())
    prefixes_to_remove = active_prefixes - {target_prefix}
    for r in list(admin_rules):
        parts = r.rule.strip('/').split('/')
        if not parts:
            continue
        head = parts[0]
        if head in prefixes_to_remove:
            try:
                app.url_map._rules.remove(r)
            except (ValueError, AttributeError):
                pass
            try:
                ep_rules = app.url_map._rules_by_endpoint.get(r.endpoint) or []
                if r in ep_rules:
                    ep_rules.remove(r)
            except (AttributeError, ValueError):
                pass
    # Werkzeug 3.x 的 StateMachineMatcher 会把 rule 编译为状态机，只靠 Map.update() 无法
    # 让 matcher 丢弃已删除 rule，必须显式重建 matcher。
    try:
        if hasattr(app.url_map, '_matcher'):
            merge_slashes = getattr(app.url_map, 'merge_slashes', True)
            if hasattr(app.url_map._matcher, 'add') and hasattr(app.url_map._matcher, 'update'):
                # 新建 matcher
                from werkzeug.routing.matcher import StateMachineMatcher
                app.url_map._matcher = StateMachineMatcher(merge_slashes=merge_slashes)
                for r in app.url_map._rules:
                    app.url_map._matcher.add(r)
    except Exception as e:
        app.logger.warning('重建 URL matcher 失败（后台前缀切换）：%s', e)
    # 标记 + 触发常规索引更新（_rules_by_endpoint 排序等）
    try:
        if hasattr(app.url_map, '_remap'):
            app.url_map._remap = True
        if hasattr(app.url_map, 'update'):
            app.url_map.update()
    except Exception as e:
        app.logger.warning('刷新 URL 路由索引失败（后台前缀切换）：%s', e)

    # 如果 target_prefix 就是基准前缀，无需 add（remove 已保留它）
    if target_prefix == base_prefix:
        return

    # 否则：基于缓存的基准前缀模板 rule(base_template_rules)，按 target_prefix 替换前缀后等价注册。
    # 注意：Flask 3 之后 app.add_url_rule 在处理首次请求后 AssertionError，
    # 因此直接用 Werkzeug Rule 构造后塞进 url_map._rules / _rules_by_endpoint，再统一 rebuild matcher。
    _WZRule: Any = None
    try:
        from werkzeug.routing import Rule as _WZRuleImport
        _WZRule = _WZRuleImport
    except Exception as e:
        app.logger.warning('导入 Werkzeug Rule 失败，跳过动态后台前缀规则注册：%s', e)

    new_rules_added: list[Any] = []
    existing_rules = {(rr.rule, frozenset(rr.methods or set()))
                      for rr in app.url_map.iter_rules()}
    for r in base_template_rules:
        if r.rule == f'/{base_prefix}':
            new_rule_path = f'/{target_prefix}'
        elif r.rule.startswith(f'/{base_prefix}/'):
            new_rule_path = f'/{target_prefix}' + r.rule[len(f'/{base_prefix}'):]
        else:
            continue
        methods = frozenset(r.methods or {'GET'})
        if (new_rule_path, methods) in existing_rules:
            continue

        try:
            if _WZRule is not None:
                # Werkzeug Rule 原生只接受少量参数（与 Flask App.add_url_rule 不同层）。
                # endpoint 已在构造时传入，且 url_map.add/append 会自动绑定。
                kwargs: dict[str, Any] = {}
                if r.methods:
                    kwargs['methods'] = list(r.methods - {'HEAD', 'OPTIONS'})
                if r.defaults:
                    kwargs['defaults'] = dict(r.defaults)
                if r.strict_slashes is not None:
                    kwargs['strict_slashes'] = r.strict_slashes
                new_r = _WZRule(new_rule_path, endpoint=r.endpoint, **kwargs)
                # 必须先 bind 到 url_map，StateMachineMatcher 才会接受该 rule
                new_r.bind(app.url_map)
                app.url_map._rules.append(new_r)
                ep_list = app.url_map._rules_by_endpoint.setdefault(r.endpoint, [])
                ep_list.append(new_r)
                new_rules_added.append(new_r)
                existing_rules.add((new_rule_path, methods))
            else:
                app.add_url_rule(
                    new_rule_path,
                    endpoint=r.endpoint,
                    methods=list(r.methods - {'HEAD', 'OPTIONS'}) if r.methods else None,
                    defaults=r.defaults if hasattr(r, 'defaults') else None,
                    strict_slashes=r.strict_slashes,
                )
                existing_rules.add((new_rule_path, methods))
        except Exception as _e:
            app.logger.warning('register dynamic admin rule failed: %s endpoint=%s err=%s',
                               new_rule_path, r.endpoint, repr(_e))
            pass

    # 新增完毕后：重建 StateMachineMatcher + update 索引，保证新 rule 可匹配且可 url_for
    if new_rules_added:
        try:
            if hasattr(app.url_map, '_matcher'):
                merge_slashes = getattr(app.url_map, 'merge_slashes', True)
                if hasattr(app.url_map._matcher, 'add'):
                    from werkzeug.routing.matcher import StateMachineMatcher
                    app.url_map._matcher = StateMachineMatcher(merge_slashes=merge_slashes)
                    for _r in app.url_map._rules:
                        app.url_map._matcher.add(_r)
        except Exception as e:
            app.logger.warning('新增规则后重建 URL matcher 失败：%s', e)
        try:
            if hasattr(app.url_map, '_remap'):
                app.url_map._remap = True
            if hasattr(app.url_map, 'update'):
                app.url_map.update()
        except Exception as e:
            app.logger.warning('新增规则后刷新 URL 路由索引失败：%s', e)
