# ZhyCMS

**维护状态：低频维护模式（Maintenance Mode / Best-effort）**

> 本项目核心功能已稳定并满足原始场景需求，目前已停止新功能开发，酌情处理**严重安全漏洞**与**文档勘误**。
>
> - **Issue 处理**：新功能请求（Feature Request）大概率不会合并。
> - **PR 合并**：欢迎修复明确 Bug、补充部署文档或 Docker 兼容性的轻量 PR；涉及大规模重构的 PR 请先开 Issue 讨论，避免白费精力。
> - **推荐用法**：如果你需要深度定制或长期商业依赖，建议直接 **Fork 后自行维护分支**。

一个基于 Flask 的轻量级企业内容管理系统，内置多主题模板引擎、栏目级模板选择、自定义字段、表单收集、SEO 优化、全文搜索、对象存储等能力，适合搭建企业官网、资讯门户、产品展示站等。

<p>
  <img alt="Version" src="https://img.shields.io/badge/version-3.4.1-2e6df6?style=flat-square">
  <img alt="License" src="https://img.shields.io/badge/license-MulanPSL--2.0-blue?style=flat-square">
  <img alt="Python" src="https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white">
  <img alt="Docker" src="https://img.shields.io/badge/docker-ready-2496ED?style=flat-square&logo=docker&logoColor=white">
  <a href="https://hub.docker.com/r/pollybird/zhycms"><img alt="Docker Pulls" src="https://img.shields.io/docker/pulls/pollybird/zhycms?style=flat-square&logo=docker&logoColor=white&label=pulls"></a>
  <img alt="Platform" src="https://img.shields.io/badge/platform-amd64%20%7C%20arm64-2496ED?style=flat-square&logo=docker&logoColor=white">
  <img alt="Tests" src="https://img.shields.io/badge/tests-1084%20passed-brightgreen?style=flat-square">
  <a href="https://github.com/pollybird/zhycms/stargazers"><img alt="GitHub Stars" src="https://img.shields.io/github/stars/pollybird/zhycms?style=flat-square&logo=github&label=star"></a>
</p>

**当前版本：v3.4.1**（部署安全与测试稳定性修复：可选反向代理真实 IP/HTTPS 识别（后台「安全设置 → 访问来源识别」可配，或环境变量 `ZHYCMS_TRUSTED_PROXY_COUNT`）、多 worker 与共享缓存互斥（worker 默认 1）、compose 数据库口令强制校验、依赖锁文件哈希安装、文章列表复合索引（迁移 `0022`）、sitemap 文章优先级错误默认值修正（迁移 `0023`）。详见 [CHANGELOG](CHANGELOG.md)、[UPGRADE](UPGRADE.md)）

> **授权声明（人大金仓 KingbaseES / 达梦 DM8）**：本项目**仅实现对上述数据库的适配支持**。
> KingbaseES 与达梦 DM8 均为商业软件，其安装包、客户端工具与授权文件（license）
> **需用户自行到官方下载并获取官方授权**（KingbaseES：
> <https://www.kingbase.com.cn/download.html>；达梦：<https://www.dameng.com/>）。
> 本仓库不提供、不分发上述产品的二进制或许可证。

**项目官网：[https://zhycms.tzzhy.cn/](https://zhycms.tzzhy.cn/)**（官网与使用文档）

**在线演示**

- 前台：[https://demo.zhycms.tzzhy.cn/](https://demo.zhycms.tzzhy.cn/)
- 后台：[https://demo.zhycms.tzzhy.cn/admin/login?next=/admin/](https://demo.zhycms.tzzhy.cn/admin/login?next=/admin/)
- 后台演示账号：`admin` / `demo1234`
- 会员演示账号：`demo` / `demo1234`

> 如果这个项目对你有帮助，欢迎点个 **Star** 支持一下；也欢迎在 Gitee / GitHub 提 Issue、发 PR 一起共建。

---

## 目录

- [简介](#简介)
- [界面预览](#界面预览)
- [核心特性](#核心特性)
- [更新日志](#更新日志)
- [快速开始](#快速开始)
  - [环境要求](#环境要求)
  - [本地开发](#本地开发)
  - [Docker 部署](#docker-部署)
  - [生产部署](#生产部署)
- [目录结构](#目录结构)
- [核心功能详解](#核心功能详解)
  - [主题系统](#主题系统)
  - [页面构建器](#页面构建器)
  - [插件机制](#插件机制)
  - [国际化](#国际化)
  - [数据库迁移](#数据库迁移)
  - [全文搜索](#全文搜索)
  - [对象存储](#对象存储)
  - [安全体系](#安全体系)
  - [SEO 与性能](#seo-与性能)
  - [内容工作流](#内容工作流)
  - [审计日志](#审计日志)
- [开发者文档](#开发者文档)
- [升级指南](#升级指南)
- [Star 支持](#star-支持)
- [参与贡献](#参与贡献)
- [安全合规说明（等保二级）](#安全合规说明等保二级)
- [许可证](#许可证)

---

## 简介

ZhyCMS 采用 **Flask + SQLAlchemy + Jinja2** 技术栈，以「插件优先、主题驱动」为架构理念，在保持轻量的同时覆盖企业建站的核心需求：

- 前台：多主题切换、栏目级模板选择、伪静态、全文搜索、多语言
- 后台：RBAC 权限、内容工作流、审计日志、备份恢复、表单收集
- 扩展：插件零侵入扩展、REST API、对象存储、统计代码

---

## 界面预览

以下截图取自内置演示数据（制造业主题），完整功能可在 [在线演示](https://demo.zhycms.tzzhy.cn/) 体验（后台演示账号 `admin` / `demo1234`）。

### 前台

| 首页（轮播 + 产品展示） |
| :---: |
| ![前台首页](docs/screenshots/home.png) |

### 后台

| 仪表盘 | 文章管理（工作流状态与批量操作） |
| :---: | :---: |
| ![后台仪表盘](docs/screenshots/admin-dashboard.png) | ![文章管理](docs/screenshots/admin-articles.png) |
| **文章编辑（富文本 / Markdown 双模式）** | **可视化页面构建器** |
| ![文章编辑](docs/screenshots/admin-editor.png) | ![页面构建器](docs/screenshots/admin-builder.png) |
| **插件管理（启用 / 禁用 / 上传安装）** | **主题管理（内置 8 套主题）** |
| ![插件管理](docs/screenshots/admin-plugins.png) | ![主题管理](docs/screenshots/admin-themes.png) |

---

## 核心特性

| 特性 | 说明 | 版本 |
|------|------|------|
| **多主题模板系统** | 前台模板按主题组织，后台一键切换；内置 8 套主题（含 2 套英文主题） | v1.0 |
| **主题管理** | 上传/启用/删除/打包下载主题压缩包，缺失模板自动兜底 | v2.2 |
| **插件机制** | `plugins/<slug>/` 零侵入扩展，启停即时生效、无需重启 | v2.2 |
| **国际化（i18n）** | Flask-Babel 界面文案 + 内容级多语言翻译表（文章/栏目/碎片/产品/表单/岗位/友情链接，v2.5.2 起含产品规格参数与岗位部门/地点/薪资） | v2.3/v2.5 |
| **Redis 缓存** | 环境变量自动检测，RedisCache + 服务端 Session，支撑多实例负载均衡 | v2.5 |
| **数据库迁移** | Flask-Migrate（Alembic）管理 schema 版本，支持回滚 | v2.4 |
| **全文搜索** | 默认 Tantivy（Rust 内核）+ pkuseg 中文分词，可选 Meilisearch；多语言检索、插件内容接入、SQL 兜底 | v2.4 |
| **对象存储 OSS** | 阿里云 OSS / 腾讯云 COS / 七牛云 Kodo，一键迁移本地文件上云 | v2.4 |
| **Docker 部署** | 官方镜像 `pollybird/zhycms` 已发布，MySQL/PostgreSQL 一键启动，支持本地构建 | v2.4 |
| **REST API** | `/api/v1/` 只读端点，Token 鉴权 + CORS，适合小程序/Headless | v2.2 |
| **RBAC 权限** | 角色/权限点两级模型，菜单与按钮级授权，栏目级内容粒度 | v2.0 |
| **内容工作流** | 草稿 → 待审核 → 已发布/已驳回，版本快照与对比还原 | v2.0 |
| **审计日志** | 登录、配置变更、内容 CRUD 等全量留痕，支持多维度检索 | v2.0 |
| **SEO 优化** | 伪静态、sitemap、robots.txt、页面缓存、图片默认 ALT | v2.0 |
| **表单收集** | 可视化表单设计，提交后邮件/企业微信实时通知 | v2.0 |
| **备份恢复** | MySQL/PostgreSQL/JSON 三种方式，一键备份与恢复 | v2.0 |
| **前台会员体系** | 社区插件 `member`：注册/登录/资料/改密/找回密码、微信/QQ 一键登录、短信验证码登录、注册协议、栏目会员可见性 | v2.6.4 |
| **插件依赖治理** | `manifest.json` 支持 `requires`/`extends`/`min_core_version`，启用强校验 + 禁用反向依赖校验 | v2.6.4 |
| **可视化页面构建器** | 自研轻量拖拽构建器：24 个 Bootstrap 组件（BS5/BS4 双栈）、四页面类型（首页/单页/列表/文章详情）、草稿/发布/修订回滚、中英双语与会员可见性、iframe 内服务端真实渲染；插件可注册自有组件并贡献默认布局片段（启用即开箱即用） | v3.0.0 |
| **站群模式（多站点）** | 一个后端实例 + 一个库按站点切分内容：独立域名 / 泛解析子域解析、后台站点 CRUD 与切换、站点级配置/主题/SEO、搜索与缓存按站隔离、会员共享或独立、插件站群 SDK；默认站点 0 单站点部署零感知 | v3.2.0 |
| **数据库迁移插件** | 内置插件 `db_migrator`（默认不启用）：后台一键把 SQLite 开发库迁移到 MySQL/PostgreSQL，建表+数据复制+序列重置，目标库非空保护，支持迁移后免重启热切换 | v3.1.0 |
| **信创适配** | 数据库新增 **openGauss 7.0**（内置方言、向导可选、备份恢复适配），缓存新增 **openAMDC 1.0.0**（协议零改动、运行态自动识别），提供信创镜像与 Compose 编排 | v3.3.0 |
| **信创适配（增量）** | 数据库新增 **人大金仓 KingbaseES V9**（pg 兼容模式，内置方言、复用 `psycopg2-binary`、向导可选、备份恢复适配 `sys_dump`/`ksql`），新增 `docker-compose.kingbase.yml` 与部署文档；无迁移、无新增依赖 | v3.3.1 |
| **信创适配（达梦）** | 数据库新增 **达梦 DM8**（`dmpython` + `dmSQLAlchemy`，内置方言补齐整数主键 `IDENTITY`、向导可选、备份恢复适配 `dexp`/`dimp`），新增 `requirements-dm.txt` 与部署文档；无数据库迁移、`requirements.txt` 不变 | v3.3.2 |
| **信创适配（PolarDB）** | 数据库新增 **PolarDB for PostgreSQL 15**（Apache 2.0 开源，内置 `polardb_pg` 方言、复用 `psycopg2-binary`、向导可选、备份恢复适配 `pg_dump`/`psql`），新增 `docker-compose.polardb.yml` 与部署文档；无数据库迁移、无新增 Python 依赖 | v3.3.3 |
| **后台短信二次验证** | 内置插件 `admin_sms_2fa`（默认不启用）：密码校验通过后再输入短信验证码；日志 / 阿里云 / 通用 HTTP 通道，验证码有效期、发送频控、单码失败上限与未绑定手机号策略 | v3.4.0 |

---

## 更新日志

完整的版本变更与升级说明见 [CHANGELOG](CHANGELOG.md) 与 [UPGRADE](UPGRADE.md)。

## 快速开始

### 环境要求

- Python 3.10+（CI 覆盖 3.10 / 3.11 / 3.12 / 3.13，3.14 实验性）
- 数据库：**MySQL 5.7+** / **PostgreSQL 12+** / **openGauss 7.0**（v3.3.0 起）/ **人大金仓 KingbaseES V9**（v3.3.1 起，pg 兼容模式）/ **达梦 DM8**（v3.3.2 起；生产推荐其一）
- 缓存（可选）：**Redis 6.2+** 或 **openAMDC 1.0.0**（v3.3.0 起，Redis 协议兼容）
- SQLite 仅用于开发/测试（不支持并发写入）

| 后端 | 版本 | 状态 | 说明 |
| --- | --- | --- | --- |
| MySQL / MariaDB | 5.7+ / 11.4 | 完整支持 | 默认生产方案 |
| PostgreSQL | 12+ | 完整支持 | 默认生产方案 |
| openGauss | 7.0.0（实测 7.0.0-RC3） | 已验证（x86_64 + aarch64/鲲鹏） | 需 openGauss 官方 psycopg2 驱动，见 [部署文档](docs/DEPLOY_OPENGAUSS.md) |
| 人大金仓 KingbaseES | V9（实测 V9R1C10） | 已验证（pg 兼容模式，x86_64 + aarch64/鲲鹏） | 复用标准 `psycopg2-binary`，无需专用驱动；备份/恢复需客户端工具，见 [部署文档](docs/DEPLOY_KINGBASE.md) |
| 达梦 DM8 | DM8（x86_64） | 已验证（x86_64 本地验证） | 需安装 `dmpython` + `dmSQLAlchemy`；备份/恢复需 `dexp`/`dimp`，见 [部署文档](docs/DEPLOY_DM.md) |
| PolarDB for PostgreSQL | 15（实测 15.20.5.0） | 已验证（x86_64；aarch64 由 CI 覆盖） | Apache 2.0 开源，复用标准 `psycopg2-binary`；备份/恢复用 `pg_dump`/`psql`，见 [部署文档](docs/DEPLOY_POLARDB.md) |
| SQLite | 3.x | 仅开发/测试 | 不支持并发写入 |
| Redis | 6.2+ | 完整支持 | 配置 `REDIS_URL` 启用 |
| openAMDC | 1.0.0 | 已验证（x86_64 + aarch64/鲲鹏） | 协议兼容，见 [部署文档](docs/DEPLOY_OPENAMDC.md) |
| GBase | 8a / 8c / 8s | 官方不再计划适配 | 不提供官方支持；如需使用，可参照 KingbaseES / 达梦 / PolarDB 文档自行适配，见 [信创适配专题](docs/XINCHUANG_ADAPTATION.md) |

> **授权声明（人大金仓 KingbaseES / 达梦 DM8）**：本项目**仅实现对上述数据库的适配支持**。
> KingbaseES 与达梦 DM8 均为商业软件，其安装包、客户端工具与授权文件（license）
> **需用户自行到官方下载并获取官方授权**（KingbaseES：
> <https://www.kingbase.com.cn/download.html>；达梦：<https://www.dameng.com/>）。
> 本仓库不提供、不分发上述产品的二进制或许可证。

### 信创适配专题

官方在信创数据库方面**已实现并验证 openGauss 7.0**（v3.3.0，x86_64 + aarch64/鲲鹏）、
**人大金仓 KingbaseES V9**（v3.3.1，pg 兼容模式，x86_64 + aarch64/鲲鹏）与
**达梦 DM8**（v3.3.2，x86_64 本地验证），并为 openGauss 与 openAMDC
场景提供 x86_64 / aarch64 多架构镜像；openAMDC 1.0.0 已在双架构完成端到端实测。
南大通用 GBase（8a / 8c / 8s）**官方不再计划适配**，PolarDB-X（MySQL 协议）尚未适配。
至此 v3.3.3 信创数据库适配阶段性收尾；如需自行适配 GBase，可参照已验证后端
（openGauss / KingbaseES / 达梦 DM8 / PolarDB）的代码与部署文档，
[信创适配专题](docs/XINCHUANG_ADAPTATION.md)
提供了按「方言 / 驱动 / URI / 备份工具」分层的参考思路与提交要求。

欢迎所有人提交适配代码、测试、部署文档或实测报告：可先开 Issue 说明数据库产品、
版本、架构与已验证项，再按专题中的接入点提交 PR。未经实测的能力不会被声明为支持。

### 本地开发

```bash
# 克隆代码（三平台镜像同步，任选其一）
git clone https://gitee.com/pollybird/zhycms          # Gitee（国内推荐）
# git clone https://gitcode.com/pollybird/ZhyCMS       # GitCode
# git clone https://github.com/pollybird/zhycms        # GitHub
cd zhycms

# 创建虚拟环境
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate

# 安装依赖（国内建议用镜像源）
pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

# 启动开发服务器
python run.py
```

浏览器访问 http://127.0.0.1:5000，首次访问自动跳转到 `/setup` 初始化向导。

### Docker 部署

官方镜像已发布到 **Docker Hub**（`pollybird/zhycms`）、**GitHub Container Registry**（`ghcr.io/pollybird/zhycms`）和 **阿里云 ACR**（`crpi-9u7ztjb0thx22k1a.cn-hangzhou.personal.cr.aliyuncs.com/pollybird/zhycms`），当前已发布镜像版本 **v3.4.1**，全部提供 x86_64 / aarch64 多架构，开箱即用，无需本地构建：

```bash
# 1. 配置环境变量
cp docker/.env.example .env
# 必填：SECRET_KEY 与数据库密码（v3.4.1 起数据库口令无弱默认值，留空会在启动时报错）
# 也可直接运行 docker/install.sh，由向导生成完整 .env

# 2. 启动（MySQL 8.4，镜像 pollybird/zhycms:mysql）
docker compose -f docker-compose.mysql.yml up -d

# 或启动（PostgreSQL 16，镜像 pollybird/zhycms:postgresql）
docker compose -f docker-compose.postgresql.yml up -d

# 3. 访问 http://localhost:5000 完成初始化
```

> 编排文件会自动注入 `ZHYCMS_DB_URI`，初始化向导第 2 步将显示「由部署环境统一配置（数据库类型）」，无需手工填写连接信息；数据库密码只需在 `.env` 中维护。

> 也可直接拉取镜像：
> - Docker Hub：`docker pull pollybird/zhycms:mysql`（或 `:postgresql` / `:latest` / `:v3.4.1` / `:opengauss` / `:polardb`）
> - GitHub GHCR：`docker pull ghcr.io/pollybird/zhycms:mysql`（或 `:postgresql` / `:latest` / `:v3.4.1` / `:opengauss` / `:polardb`）
> - 阿里云 ACR（国内推荐，速度快）：`docker pull crpi-9u7ztjb0thx22k1a.cn-hangzhou.personal.cr.aliyuncs.com/pollybird/zhycms:mysql`（或 `:postgresql` / `:latest` / `:v3.4.1` / `:opengauss` / `:polardb`）
>
> `mysql` / `postgresql` / `latest` / `v3.4.1` 指向同一多架构镜像（x86_64 / aarch64），内置 MySQL / PostgreSQL 驱动，通过 `ZHYCMS_DB_URI` 切换数据库；`opengauss` / `polardb` 为内置对应驱动与客户端的变体镜像。GHCR 镜像默认与 GitHub 账号关联，如需匿名拉取请到 GitHub Packages 页面将可见性改为 Public。

#### 信创部署（openGauss + openAMDC）

```bash
# 1. 配置环境变量（OPENGAUSS_PASSWORD 需含大小写、数字与特殊字符）
cp docker/.env.example .env

# 2. 启动 openGauss 编排（默认启用 openAMDC 缓存，镜像 pollybird/zhycms:opengauss）
docker compose -f docker-compose.opengauss.yml up -d

# 3. 如需改用 Redis（默认使用 openAMDC）
docker compose -f docker-compose.opengauss.yml --profile redis up -d
# 并在 .env 设置 REDIS_URL=redis://redis:6379/0
```

> - openGauss 镜像：`pollybird/opengauss:7.0.0`（x86_64 / aarch64 多架构，内置 openblas 与 libatomic）
> - 应用镜像：`pollybird/zhycms:opengauss`（x86_64 / aarch64 多架构，内置对应架构的 openGauss 驱动）
> - openAMDC 镜像：`pollybird/openamdc:1.0.0`（x86_64 / aarch64 多架构，源码固定 commit 构建，信创专用编排默认启动）
> - 详细步骤与故障速查见 [openGauss 部署](docs/DEPLOY_OPENGAUSS.md)、[openAMDC 部署](docs/DEPLOY_OPENAMDC.md)
> - 验证范围：openGauss 7.0 x86_64 + aarch64（鲲鹏）；openAMDC 1.0.0 x86_64 + aarch64（鲲鹏）；zhycms 应用镜像已完成双架构构建与初始化验证；openAMDC Sentinel 自动切换与 TLS 未经验证

#### 信创部署（人大金仓 KingbaseES）

> **授权声明**：本项目**仅实现对 KingbaseES 的适配支持**。KingbaseES 为商业软件，其 Docker 镜像、客户端工具与授权文件（license）需用户自行到 <https://www.kingbase.com.cn/download.html> 下载并获取官方授权；本仓库不分发其二进制或许可证。

```bash
# 0. 先加载官方 KingbaseES 镜像（镜像与授权请自行从官方获取）
docker load -i KingbaseES_V009R001C010B0004_x86_64_Docker.tar

# 1. 配置环境变量（修改 SECRET_KEY 与 KINGBASE_PASSWORD）
cp docker/.env.example .env

# 2. 启动 KingbaseES 编排（默认启用 openAMDC 缓存；应用镜像复用默认 pollybird/zhycms:latest）
docker compose -f docker-compose.kingbase.yml up -d

# 3. 可选搜索；如需改用 Redis（默认使用 openAMDC）
docker compose -f docker-compose.kingbase.yml --profile meilisearch up -d
docker compose -f docker-compose.kingbase.yml --profile redis up -d
# 并在 .env 设置 REDIS_URL=redis://redis:6379/0
```

> - 应用镜像：`pollybird/zhycms:latest`（默认镜像已含 `psycopg2-binary`；KingbaseES 为 PG 协议兼容，连接与迁移无需专用驱动或新镜像变体）
> - KingbaseES 镜像：需用户自行 `docker load` 官方镜像（默认镜像名 `kingbase_v009r001c010b0004_single_x86:v1`，可用 `.env` 中 `KINGBASE_IMAGE` 覆盖）
> - 仅支持 `DB_MODE=pg`；默认端口 `54321`、管理账号 `system`；编排会自动创建应用库 `zhycms`，并把客户端工具（`sys_dump` / `ksql`）挂载给应用
> - 备份/恢复密码经 `KINGBASE_PASSWORD` 环境变量注入（ksql / sys_dump 不识别 `PGPASSWORD`）；裸机部署需自行配置 `ZHYCMS_KINGBASE_BIN` 与 `LD_LIBRARY_PATH`
> - 详细步骤、连接参数、备份恢复与故障速查见 [KingbaseES 部署](docs/DEPLOY_KINGBASE.md)
> - 验证范围：KingbaseES V9R1C10 x86_64 + aarch64（鲲鹏，pg 模式）；oracle / mysql / sqlserver 兼容模式未验证

如需本地构建或使用 MariaDB 方案，仍可用通用编排文件：

```bash
docker compose --profile mysql up -d      # 本地构建 + MySQL
docker compose --profile mariadb up -d    # 本地构建 + MariaDB 11.4
docker compose --profile postgres up -d   # 本地构建 + PostgreSQL
```

容器启动时自动执行数据库迁移、编译 i18n 翻译并启动 gunicorn。`instance/` 和上传目录通过 volume 持久化。

### 生产部署

```bash
# 方式一：直接运行
ZHYCMS_ENV=production ZHYCMS_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')" python run.py

# 方式二：gunicorn（推荐）
gunicorn -w 4 -b 0.0.0.0:5000 "run:app"

# 方式三：Docker（见上文）
```

> 生产环境请务必使用 MySQL/PostgreSQL，并设置强密钥。

---

## 目录结构

```
zhycms/
├── app/
│   ├── admin/              # 后台模块（栏目、文章、用户、角色、审计、备份、设置等）
│   ├── frontend/           # 前台模块
│   │   └── templates/
│   │       └── themes/     # 前台主题目录（含 css/js/images/fonts）
│   ├── models/             # 数据模型（用户、RBAC、审计、工作流、备份、上传等）
│   ├── translations/       # 国际化翻译文件
│   ├── utils/              # 工具模块（上传、通知、备份、存储、主题等）
│   ├── static/             # 静态资源
│   ├── __init__.py         # 应用工厂
│   ├── config.py           # 配置
│   ├── builder/            # 页面构建器（组件注册表/Schema/渲染器/默认布局/插件片段合并）
│   ├── plugin_system.py    # 插件运行时
│   ├── plugin_api.py       # PluginBase 基类
│   └── extensions.py       # 扩展初始化
├── plugins/                # 插件目录
│   ├── banner/             # 轮播图插件
│   ├── product/            # 产品展示插件
│   ├── recruit/            # 招聘管理插件
│   ├── tutorial/           # 教程中心插件
│   ├── friend_link/        # 友情链接插件
│   ├── form/               # 自定义表单插件
│   ├── analytics/          # 统计代码插件
│   ├── oss_storage/        # 对象存储插件
│   ├── auto_translate/     # 一键翻译插件
│   ├── db_migrator/        # 数据库迁移插件（默认不启用）
│   └── member/             # 前台用户中心插件（社区插件）
├── migrations/             # Alembic 数据库迁移脚本
├── docker/                 # Docker 部署辅助文件（含 openamdc/、opengauss/ 镜像构建）
├── scripts/                # 运维与自测脚本（压测三件套：bench_seed 造数 / bench_loadgen 客户端 / bench_suite 场景编排）
├── instance/               # 实例数据（数据库、配置、备份、索引等）
├── requirements.txt        # 核心依赖
├── requirements.lock       # 核心 + 开发依赖锁（带哈希，CI / 本地复现用）
├── requirements-prod.txt   # 生产依赖（gunicorn + gevent）
├── requirements-prod.lock  # 生产镜像锁（带哈希，Dockerfile 使用）
├── requirements-opengauss.txt  # 可选：openGauss 官方 SQLAlchemy 方言
├── requirements-opengauss.lock # 上述可选依赖的哈希锁
├── requirements-dm.txt     # 可选：达梦 DM8 驱动与方言
├── requirements-dm.lock    # 上述可选依赖的哈希锁（SQLAlchemy 固定 2.0.x）
├── Dockerfile              # 多阶段构建镜像（可选打入 openGauss 驱动）
├── docker-compose.yml      # 通用编排文件（--profile mysql/mariadb/postgres/openamdc，本地构建）
├── docker-compose.mysql.yml      # MySQL 独立编排（拉取 pollybird/zhycms:mysql）
├── docker-compose.postgresql.yml # PostgreSQL 独立编排（拉取 pollybird/zhycms:postgresql）
├── docker-compose.opengauss.yml  # openGauss 独立编排（拉取 pollybird/zhycms:opengauss）
├── wsgi.py                 # 生产 WSGI 入口
├── run.py                  # 开发启动入口
└── babel.cfg               # pybabel 提取配置
```

---

## 核心功能详解

完整清单（11 个模块、含版本标注与关联文档）见 [docs/FEATURES.md](docs/FEATURES.md)。要点：

- **主题与构建器**：多主题即时切换、zip 上传 8 步安全校验、栏目级模板；原生拖拽页面构建器（24 个组件、四作用域、草稿/发布/修订，「构建器为主 + 手写模板兜底」双轨）
- **插件机制**：`plugins/<slug>/` + `manifest.json` 零侵入扩展，运行时启停；支持 `requires` / `extends` / `min_core_version` 校验；9 个内置插件 + 3 个社区插件
- **国际化**：界面文案与内容级多语言（翻译表 + `t()` 回退）、结构化字段翻译、插件独立翻译域、多级 Locale 选择
- **搜索与存储**：Tantivy + pkuseg 默认、可选 Meilisearch、多语言分索引、异常回退 SQL LIKE；本地与对象存储驱动
- **安全体系**：CSP、SVG 上传管控、密码策略、后台二次验证、审计日志、敏感配置加密入库
- **数据与运维**：Alembic 统一迁移与旧站自动升级、一键换库、SEO/sitemap/伪静态/页面缓存、内容工作流与审计

## 开发者文档

普通使用者（网站编辑、栏目管理员、运营人员）请先读 **[使用者手册](docs/USER_MANUAL.md)**：面向非技术人员的后台操作指南（栏目与文章、内容工作流、页面构建器、碎片、表单收集、会员、站点设置、主题外观、插件使用、多站点切换、审计日志、常见问题）。

深入开发与运维排障请阅读仓库 `docs/` 目录下的权威文档：

| 文档 | 内容 |
| --- | --- |
| [docs/USER_MANUAL.md](docs/USER_MANUAL.md) | 使用者手册（v3.4.1，19 章）：后台登录与界面、内容模型、栏目/文章/碎片、内容工作流与版本回滚、页面构建器、媒体上传、表单收集、会员、站点与全局设置、主题与外观、插件使用、多站点、安全与审计、备份恢复、常见问题与附录 |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | 架构总览：分层结构、模块依赖图（脚本生成可校验）、启动/请求生命周期、扩展点与二次开发路径 |
| [docs/DATABASE.md](docs/DATABASE.md) | 数据库设计：核心表分组、ER 图（脚本生成可校验）、`site_id` 站群隔离规则、迁移版本对照与备份 |
| [docs/CRYPTO.md](docs/CRYPTO.md) | 加密体系：国际算法/国密算法矩阵、密文格式与兼容读取、密钥与 profile 管理、备份恢复与降级说明 |
| [docs/SETUP.md](docs/SETUP.md) | 初始化向导：4 步流程、接口与限流、状态文件、安装阶段与幂等重试、环境变量与故障处理 |
| [docs/PAGE_BUILDER.md](docs/PAGE_BUILDER.md) | 页面构建器手册：用户指南、组件开发 API、默认布局三层解析与插件贡献片段约定 |
| [docs/PLUGIN_DEV.md](docs/PLUGIN_DEV.md) | 插件开发手册：目录结构、manifest.json 字段、PluginBase API、钩子与数据模型规范，含可直接复制的最小示例插件 |
| [docs/THEME_TEMPLATE_API.md](docs/THEME_TEMPLATE_API.md) | 主题模板开发 API：模板继承链、全局变量、Jinja 过滤器与函数、页面上下文 |
| [docs/OPERATIONS_FAQ.md](docs/OPERATIONS_FAQ.md) | 运维故障排查 FAQ：常见报错、数据库迁移失败处理、缓存/主题/插件/伪静态/Docker 排障速查 |
| [docs/STRESS_TEST_REPORT.md](docs/STRESS_TEST_REPORT.md) | HTTP 压力测试报告（v3.4.1）：测试环境与方法、各场景吞吐/延迟分布、单/多 worker 扩展性、复合索引收益量化、瓶颈分析与优化建议、复现命令 |
| [docs/FEATURES.md](docs/FEATURES.md) | 核心功能详解完整版（11 个模块，含版本标注）：主题系统、页面构建器、插件机制、国际化、数据库迁移、全文搜索、对象存储、安全体系、SEO 与性能、内容工作流、审计日志 |
| [docs/DEPLOY_OPENGAUSS.md](docs/DEPLOY_OPENGAUSS.md) | openGauss 部署：两种拓扑、建库建号、pg_hba、驱动安装、备份工具与故障速查 |
| [docs/DEPLOY_KINGBASE.md](docs/DEPLOY_KINGBASE.md) | KingbaseES（人大金仓）部署：镜像加载、Compose 编排、连接参数、备份恢复（KINGBASE_PASSWORD）、限制与授权声明 |
| [docs/DEPLOY_DM.md](docs/DEPLOY_DM.md) | 达梦 DM8 部署：驱动安装、实例与 Schema 准备、向导填写、dexp/dimp 备份恢复、限制与授权声明 |
| [docs/DEPLOY_OPENAMDC.md](docs/DEPLOY_OPENAMDC.md) | openAMDC 部署：镜像构建、Compose 用法、配置项、与 Redis 差异、哨兵与 TLS 说明 |
| [docs/XINCHUANG_ADAPTATION.md](docs/XINCHUANG_ADAPTATION.md) | 信创数据库适配专题：openGauss、KingbaseES、达梦 DM8 与 PolarDB for PostgreSQL 已实现；GBase 官方不再计划适配（仅作自行适配参考） |
| [docs/DEPLOY_POLARDB.md](docs/DEPLOY_POLARDB.md) | PolarDB for PostgreSQL 15 部署指南（Docker Compose / 外部实例、备份恢复、故障速查） |
| [PLUGIN_DEPENDENCIES.md](PLUGIN_DEPENDENCIES.md) | 插件依赖 / 继承 / 最低核心版本校验详解 |
| [docs/changelog/3.x.md](docs/changelog/3.x.md) | 更新日志归档（changelog）：3.3.7 – 3.0.0 共 33 个版本，同目录另有 `2.x.md`（2.6.4 – 2.0.0）、`1.x.md`（1.1.0 – 1.0.0） |
| [docs/upgrade/3.x.md](docs/upgrade/3.x.md) | 升级指引归档（upgrade）：v2.6.x → v3.0.0 至 v3.0.x → v3.1.0 共 33 段，同目录另有 `2.x.md`（v2.6.3 → v2.6.4 至 v2.2.x → v2.3.0） |
| [docs/upgrade/v1-to-v2.md](docs/upgrade/v1-to-v2.md) | zhycms v1.1 → v2.0 升级迁移指南：升级前必读、兼容性、自动脚本 / 手工迁移、验证清单、回滚、结构变更明细（原文照搬） |

在线 Wiki 见 Gitee / GitCode / GitHub 仓库 Wiki 页（三平台镜像同步）。

---

## 升级指南

各版本的升级步骤、兼容性说明与回滚方式见 [UPGRADE](UPGRADE.md)。

---

## Star 支持

如果 ZhyCMS 帮你快速搭起了站点，欢迎在 [GitHub](https://github.com/pollybird/zhycms) / [Gitee](https://gitee.com/pollybird/zhycms) / [GitCode](https://gitcode.com/pollybird/ZhyCMS) 点个 **Star**，这是对项目最直接的鼓励；也欢迎提 Issue、发 PR 一起共建。

---

## 参与贡献

欢迎报告问题与提交 PR！

- 请先阅读 [CONTRIBUTING.md](./CONTRIBUTING.md)（环境搭建/开发规范/提交规范）
- 变更历史见 [CHANGELOG.md](./CHANGELOG.md)
- 社区规范见 [CODE_OF_CONDUCT.md](./CODE_OF_CONDUCT.md)
- 漏洞报告请勿使用公开 Issue，详见 [SECURITY.md](./SECURITY.md)

---

## 安全合规说明（等保二级）

本项目在安全架构与功能设计阶段，参照了网络安全等级保护第二级（等保二级）的相关标准要求进行规划与实现。本项目尚未委托具备资质的测评机构开展等级测评，亦未取得备案证明或测评报告。

上述“参照设计”的表述不构成对项目已通过等保测评、已获得任何合规认证或已满足特定监管要求的声明。任何将本项目部署于受等保制度约束场景的运营者，应依据《信息安全等级保护管理办法》及相关标准，自行完成定级、备案、建设整改与等级测评等法定义务。

---

## 许可证

本项目自 **v3.2.7** 起基于 [木兰宽松许可证第2版（Mulan PSL v2）](http://license.coscl.org.cn/MulanPSL2) 开源，许可证全文见 [LICENSE](./LICENSE)；**v3.2.6 及之前版本**仍基于 Apache License 2.0 发布，全文见 [licenses/LICENSE-APACHE-2.0](./licenses/LICENSE-APACHE-2.0)。

随项目分发的前端第三方组件（CKEditor 5、Bootstrap、Font Awesome 等）仍受各自许可证约束，版权声明、许可证全文与署名要求见 [THIRD_PARTY_NOTICES](./THIRD_PARTY_NOTICES)。

Copyright 2026 泰州姜堰钟毓信息技术有限公司