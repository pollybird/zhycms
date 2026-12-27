# ZhyCMS

开箱即用的多站点内容管理系统（Flask + SQLAlchemy）：内容、会员、插件、页面构建器与站群一体化。镜像内置运行依赖与多数据库驱动，首次访问自动进入安装向导。

**当前版本：v3.4.1**　·　x86_64 / aarch64 多架构　·　木兰宽松许可证 第2版（MulanPSL-2.0）

## 特性

- **内容与站点**：文章 / 栏目 / 页面 / 碎片 / 导航，工作流与版本对比、回收站、批量操作
- **站群（多站点）**：一套实例承载多站点，独立域名 / 子域 / 子目录，数据按 `site_id` 隔离
- **主题与页面构建器**：多主题即时切换、zip 上传校验；原生拖拽构建器（24 个组件，草稿 / 发布 / 修订）
- **会员与权限**：注册登录、分组权限、后台角色与操作审计
- **插件机制**：`plugins/<slug>/` + `manifest.json` 零侵入扩展，运行时启停（内置 9 个，含短信二次验证）
- **数据库**：MySQL 8.4 / PostgreSQL 16 / openGauss / KingbaseES / DM8 / PolarDB for PostgreSQL
- **信创适配**：openGauss + openAMDC 完整编排与专用镜像
- **国际化**：界面与内容级多语言、插件独立翻译域
- **搜索**：Tantivy + pkuseg（默认）或 Meilisearch，异常自动回退 SQL LIKE
- **安全**：CSP、SVG 上传管控、密码策略、后台二次验证、敏感配置加密、审计日志
- **SEO 与性能**：sitemap / robots / 伪静态 / 页面缓存 / 列表复合索引

## 镜像标签

| 标签 | 说明 |
|---|---|
| `latest` / `v3.4.1` / `mysql` / `postgresql` | 同一镜像，内置 MySQL 与 PostgreSQL 驱动，通过 `ZHYCMS_DB_URI` 切换 |
| `opengauss` | 内置对应架构的 openGauss 驱动与客户端 |
| `polardb` | 内置 PolarDB for PostgreSQL 驱动 |

> `v3.4.1` 与 `mysql` / `postgresql` / `latest` 内容一致；`latest` 随最新稳定版移动。
> 同一标签同时提供 `linux/amd64` 与 `linux/arm64`。

## 快速开始

### 方式一：单容器（SQLite，适合体验）

```bash
docker run -d --name zhycms -p 5000:5000 \
  -e SECRET_KEY="$(openssl rand -hex 32)" \
  -v zhycms-instance:/app/instance \
  -v zhycms-uploads:/app/app/static/uploads \
  pollybird/zhycms:latest
```

浏览器打开 <http://localhost:5000>，首次访问自动跳转 `/setup` 完成初始化。

### 方式二：Compose（推荐，含数据库）

```bash
git clone https://github.com/pollybird/zhycms.git && cd zhycms
./docker/install.sh                              # 交互式生成 .env（数据库口令、SECRET_KEY 等）
docker compose -f docker-compose.mysql.yml up -d # 或 docker-compose.postgresql.yml
```

编排文件会自动注入 `ZHYCMS_DB_URI`，初始化向导第 2 步显示「由部署环境统一配置」，数据库密码只需在 `.env` 中维护。

## 常用环境变量

| 变量 | 说明 |
|---|---|
| `SECRET_KEY` | 会话与加密密钥，**必填**，建议 32 字节随机串 |
| `ZHYCMS_DB_URI` | 数据库连接串；不填则用 SQLite（`/app/instance/zhycms.db`），也可在安装向导中填写 |
| `GUNICORN_WORKERS` | worker 数，默认 `1`；多 worker 必须配置 `REDIS_URL`（否则定时任务重复执行、限流/缓存各自为政） |
| `REDIS_URL` | 缓存 / 限流 / 定时任务的共享后端 |
| `ZHYCMS_TRUSTED_PROXY_COUNT` | 前置代理层数；也可在后台「安全设置 → 访问来源识别」中配置（后台设置优先） |
| `ZHYCMS_SITE_URL` | 站点绝对地址，用于生成 sitemap 等绝对链接 |

> v3.4.1 起 `MYSQL_PASSWORD`、`POSTGRES_PASSWORD`、`OPENGAUSS_PASSWORD`、`KINGBASE_PASSWORD`、`DM8_PASSWORD`、`POLARDB_PASSWORD` 等编排变量**无弱默认值**，缺失会在 compose 启动阶段直接报错。

## 反向代理 / HTTPS

前置 nginx、负载均衡或 CDN 时，请在后台「安全设置 → 访问来源识别（反向代理）」把「前置代理层数」填为实际层数（通常 `1`）。页面会显示当前请求的 `X-Forwarded-For` / `X-Real-IP` 与识别到的访客 IP、协议，便于核对；未启用时所有访客会被识别为代理 IP（影响限流、日志与 sitemap 的 `https` 绝对地址）。

## 相关链接

- GitHub：<https://github.com/pollybird/zhycms>
- Gitee：<https://gitee.com/pollybird/zhycms>
- 文档目录：<https://github.com/pollybird/zhycms/tree/main/docs>
- 更新日志 / Release：<https://github.com/pollybird/zhycms/releases>
- 升级指南：<https://github.com/pollybird/zhycms/blob/main/UPGRADE.md>
- 镜像仓库：`ghcr.io/pollybird/zhycms`、`crpi-9u7ztjb0thx22k1a.cn-hangzhou.personal.cr.aliyuncs.com/pollybird/zhycms`

## 许可证

本项目自 **v3.2.7** 起基于 [木兰宽松许可证第2版（Mulan PSL v2）](http://license.coscl.org.cn/MulanPSL2) 开源，许可证全文见 [LICENSE](https://github.com/pollybird/zhycms/blob/main/LICENSE)；**v3.2.6 及之前版本**仍基于 Apache License 2.0 发布，全文见 [licenses/LICENSE-APACHE-2.0](https://github.com/pollybird/zhycms/blob/main/licenses/LICENSE-APACHE-2.0)。

随项目分发的前端第三方组件（CKEditor 5、Bootstrap、Font Awesome 等）仍受各自许可证约束，详见 [THIRD_PARTY_NOTICES](https://github.com/pollybird/zhycms/blob/main/THIRD_PARTY_NOTICES)。

Copyright 2026 泰州姜堰钟毓信息技术有限公司
