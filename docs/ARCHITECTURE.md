# 架构总览

本文档描述 ZHYCMS 的分层结构、模块边界、启动与请求生命周期，以及二次开发的常用扩展点。
图由脚本生成并可校验，避免与代码漂移：

```bash
python scripts/generate_module_graph.py          # 更新本文模块依赖图
python scripts/generate_module_graph.py --check  # CI 校验文档是否过期
```

## 一、分层结构

| 层 | 位置 | 职责 |
| --- | --- | --- |
| 应用工厂 | `app/factory.py` | `create_app()` 编排配置、扩展、蓝图与启动步骤；注册请求钩子 |
| 启动阶段 | `app/startup/` | Alembic 引导、APScheduler 调度、JWT/Redis/搜索索引等运行时初始化 |
| 核心定制 | `app/core/` | Flask 子类与模板沙箱、后台 URL 前缀即时切换、CSP |
| 配置与扩展 | `app/config.py`、`app/extensions.py` | 多环境配置、SQLAlchemy/Flask-Login/JWT/Limiter/Babel 等扩展实例 |
| 领域模型 | `app/models/` | 内容、站群、用户权限、系统设置、Webhook 等 ORM 模型 |
| 服务层 | `app/services/` | 备份、站点任务、Webhook 投递、运行形态自检等跨模型业务 |
| 视图层 | `app/admin/`、`app/frontend/`、`app/api/` | 后台、前台主题渲染、内容 API（含 OpenAPI） |
| 插件系统 | `app/plugin_system.py`、`plugins/` | 插件发现、启用/停用、菜单与演示数据钩子 |
| 工具库 | `app/utils/` | 加密（含国密）、数据库配置、上传、搜索、密码策略等 |

## 二、目录导航

```
app/
├── __init__.py          # 兼容导出：create_app / admin_url_for
├── factory.py           # 应用工厂
├── config.py            # 环境配置（default/development/production/testing）
├── extensions.py        # 扩展单例
├── blueprints.py        # 蓝图注册 + 插件加载 + 错误处理
├── plugin_system.py     # 插件生命周期
├── core/                # Flask 子类、模板沙箱、后台前缀、CSP
├── startup/             # 迁移引导、调度器、运行时配置
├── models/              # ORM 模型（核心表）
├── services/            # 跨模型服务
├── admin/               # 后台视图（含 setup 初始化向导）
├── frontend/            # 前台主题渲染
├── api/                 # 内容 API + OpenAPI
├── utils/
│   ├── crypto/          # 加密 Provider（intl/gm）、profile、密钥派生
│   └── bootstrap/       # 默认设置、初始管理员、演示数据
└── templates/ static/   # 全局模板与静态资源
plugins/<slug>/          # 内置/社区插件（manifest.json + PluginBase）
themes/<slug>/           # 主题模板
```

## 三、模块依赖图

由 `scripts/generate_module_graph.py` 扫描 `app/` 内 import 自动生成（包级聚合）。

<!-- BEGIN:MODULE_GRAPH -->
```mermaid
graph TD
    app --> app.admin
    app --> app.api
    app --> app.builder
    app --> app.core
    app --> app.frontend
    app --> app.models
    app --> app.services
    app --> app.startup
    app --> app.utils
    app.admin --> app
    app.admin --> app.builder
    app.admin --> app.core
    app.admin --> app.frontend
    app.admin --> app.models
    app.admin --> app.services
    app.admin --> app.startup
    app.admin --> app.utils
    app.api --> app
    app.api --> app.models
    app.api --> app.services
    app.api --> app.utils
    app.builder --> app
    app.builder --> app.models
    app.builder --> app.utils
    app.core --> app
    app.core --> app.models
    app.core --> app.utils
    app.frontend --> app
    app.frontend --> app.api
    app.frontend --> app.builder
    app.frontend --> app.models
    app.frontend --> app.services
    app.frontend --> app.utils
    app.models --> app
    app.models --> app.utils
    app.services --> app
    app.services --> app.models
    app.services --> app.utils
    app.startup --> app
    app.startup --> app.frontend
    app.startup --> app.models
    app.startup --> app.services
    app.startup --> app.utils
    app.utils --> app
    app.utils --> app.builder
    app.utils --> app.models
```
<!-- END:MODULE_GRAPH -->

**依赖方向约束：**

1. `app.factory` → `app.core` / `app.startup` / `app.config` / `app.extensions` / `app.blueprints`；
2. `app.core` 与 `app.startup` **不得反向导入** `app` 包，避免循环依赖；
3. `app.factory` 不导入 `app/__init__.py`；`app/__init__.py` 仅做兼容导出；
4. 模型层不依赖视图层；服务层可依赖模型层，视图层通过服务层复用业务；
5. 插件只通过 `app/plugin_system.py` 与公开钩子接入，不直接修改核心表结构。

## 四、启动生命周期

```mermaid
sequenceDiagram
    participant WSGI as run.py / wsgi.py
    participant Factory as app.factory.create_app
    participant Ext as extensions
    participant Startup as startup.*
    participant Dir as 数据库
    WSGI->>Factory: create_app()
    Factory->>Factory: 读取配置 + 生产 DEBUG/密钥校验
    Factory->>Ext: 初始化 db / migrate / login / babel / jwt / limiter
    Factory->>Factory: Redis 探测（REDIS_URL）→ 缓存/会话/限流
    Factory->>Factory: 注册蓝图与插件、请求钩子、安全响应头
    Factory->>Dir: db.create_all() + Alembic bootstrap
    Factory->>Startup: JWT 配置、加密可用性检查、RBAC/默认站点
    Factory->>Startup: 调度器启动、异步任务恢复、搜索索引自检
    Factory-->>WSGI: app
```

关键点：

- 迁移引导位于 [app/startup/alembic.py](../app/startup/alembic.py)，新装 stamp 最新版本、旧库 baseline + upgrade；
- 调度器在 [app/startup/scheduler.py](../app/startup/scheduler.py)，多 worker + Redis 时通过领导者锁避免重复执行；
- 加密配置在 [app/utils/crypto/profile.py](../app/utils/crypto/profile.py)，文件缺失时默认 `intl`，存量安装零改动。

## 五、请求生命周期

```mermaid
sequenceDiagram
    participant Client as 浏览器/SDK
    participant App as Flask App
    participant Guard as before_request 链
    participant View as Blueprint View
    participant DB as SQLAlchemy
    Client->>App: HTTP 请求
    App->>Guard: select_site() 解析站点
    App->>Guard: check_site_status() 站点关闭校验
    App->>Guard: 初始化拦截（未装 → /setup）
    App->>Guard: CSRF 同源校验 + Session Token 校验
    App->>Guard: 动态后台前缀路由补充
    App->>View: 路由分发
    View->>DB: 查询/写入（site_id 隔离）
    View-->>App: render_template / JSON
    App->>App: after_request 安全头（CSP/X-Frame-Options 等）
    App-->>Client: 响应
```

## 六、扩展点

| 扩展点 | 入口 | 说明 |
| --- | --- | --- |
| 插件 | `plugins/<slug>/__init__.py` + `manifest.json` | 继承 `PluginBase`，实现 `get_admin_menu()`、`get_builder_widgets()`、`get_demo_data()`、`admin_login_challenge()` 等钩子 |
| 主题 | `themes/<slug>/` | 模板继承 `themes/<slug>/base.html`；前台模板 API 见 [THEME_TEMPLATE_API.md](THEME_TEMPLATE_API.md) |
| 页面构建器组件 | `app/builder/widgets/` | 组件自注册；插件可通过 `get_builder_widgets()` 贡献组件与默认布局 |
| 内容 API | `app/api/` | OpenAPI 注册表 + `scripts/generate_openapi.py` 校验覆盖率 |
| 数据库方言 | `app/utils/dialects/` | openGauss / KingbaseES / DM8 / PolarDB 方言注册 |
| 加密算法 | `app/utils/crypto/base.py` | 实现 `CryptoProvider` 接口即可扩展新 Provider |

## 七、常见二次开发路径

1. **新增后台页面**：在 `app/admin/` 下创建视图模块，使用 `admin_bp` 注册路由；模板放 `app/admin/templates/admin/<模块>/`。
2. **新增内容 API**：在 `app/api/` 注册端点并补充 OpenAPI 元数据，运行 `scripts/check_openapi.py`。
3. **新增插件**：参照 [PLUGIN_DEV.md](PLUGIN_DEV.md)，最小结构为 `manifest.json` + `__init__.py`（`Plugin` 类）。
4. **新增主题**：参照 [THEME_TEMPLATE_API.md](THEME_TEMPLATE_API.md)，至少提供 `base.html` 与首页 fixture。
5. **新增数据库迁移**：`flask db migrate -m "..."` 后用 `flask db upgrade` 验证；发布前更新 `docs/DATABASE.md` 的迁移对照表。

## 八、相关文档

- [DATABASE.md](DATABASE.md)：核心表分组、ER 图、`site_id` 隔离规则
- [CRYPTO.md](CRYPTO.md)：国密/国际算法、密文格式、密钥与 profile 管理
- [SETUP.md](SETUP.md)：初始化向导步骤、接口与失败处理
- [PLUGIN_DEV.md](PLUGIN_DEV.md)、[THEME_TEMPLATE_API.md](THEME_TEMPLATE_API.md)、[PAGE_BUILDER.md](PAGE_BUILDER.md)
