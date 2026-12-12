"""robots.txt 不得原文暴露自定义后台前缀（v3.3.6）。

改后台前缀的初衷是让地址不可猜，而 robots.txt 是公开文件。改为「首尾字母 +
通配符」后，``Disallow: /h*g/`` 仍能屏蔽 ``/huangjifeng/`` 及其子路径，
但原文不再出现在响应里。
"""
import pytest


def test_mask_keeps_head_and_tail():
    from app.utils.admin_prefix import mask_prefix_for_robots

    assert mask_prefix_for_robots('huangjifeng') == 'h*g'
    assert mask_prefix_for_robots('my-secret-admin') == 'm*n'
    # 前后带斜杠/空白的输入按前缀处理
    assert mask_prefix_for_robots('/huangjifeng/') == 'h*g'


def test_mask_leaves_default_prefix_plain():
    """默认前缀 admin 是公开约定，脱敏没有意义，也避免 /a*n/ 过宽。"""
    from app.utils.admin_prefix import DEFAULT_PREFIX, mask_prefix_for_robots

    assert mask_prefix_for_robots(DEFAULT_PREFIX) == DEFAULT_PREFIX
    assert mask_prefix_for_robots('') == ''


@pytest.mark.parametrize('prefix', ['ab', 'abc'])
def test_mask_skips_too_short_prefix(prefix):
    """≤3 位脱敏后信息量等于原文，还容易误伤，保持原样。"""
    from app.utils.admin_prefix import mask_prefix_for_robots

    assert mask_prefix_for_robots(prefix) == prefix


def test_robots_hides_custom_prefix(client, monkeypatch):
    monkeypatch.setattr(
        'app.utils.admin_prefix.load_admin_prefix', lambda: 'huangjifeng')

    body = client.get('/robots.txt').get_data(as_text=True)

    assert 'huangjifeng' not in body
    assert 'Disallow: /h*g/' in body
    # 其余默认规则保持不变
    assert body.startswith('User-agent: *\n')
    assert 'Disallow: /form/' in body
    assert 'Disallow: /search' in body
    assert 'Allow: /' in body
    assert 'Sitemap: ' in body


def test_robots_keeps_default_prefix(client, monkeypatch):
    monkeypatch.setattr(
        'app.utils.admin_prefix.load_admin_prefix', lambda: 'admin')

    body = client.get('/robots.txt').get_data(as_text=True)
    assert 'Disallow: /admin/' in body