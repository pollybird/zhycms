# ZhyCMS HTTP 压力测试报告（v3.4.1）

> 测试日期：2026-12-27　测试对象：v3.4.1（工作区当前代码）　测试方式：单机同机压测
> 结论速览：4 worker + Redis 形态在 8 vCPU 单机上把 `静态资源 / 首页缓存 / 只读 API` 稳定压到 **约 370–390 QPS**（p95 36–176ms），**全矩阵 0 个 5xx、0 超时**；主要瓶颈是**每请求约 10ms 的固定 CPU 开销**而非业务渲染，其次是文章详情页的多次查询。v3.4.1 新增的复合索引让栏目列表分页 **QPS 提升约 5.8 倍、p95 改善约 5.2 倍**。

## 一、测试目标

1. 量化当前版本在典型读路径（首页 / 栏目列表 / 文章详情 / 只读 API / 静态资源 / 404）上的吞吐与延迟分布。
2. 验证「单 worker 无 Redis」与「多 worker + Redis」两种部署形态的扩展性差异，为部署建议提供数据。
3. 量化 v3.4.1 迁移 `0022` 新增复合索引 `ix_articles_list_query` 对列表分页的实际收益。
4. 观察高并发下的稳定性（错误率、服务端日志、CPU/内存），提前暴露容量瓶颈。

## 二、测试环境

| 项 | 配置 |
| --- | --- |
| 主机 | Linux，**8 vCPU**；服务端与压测客户端同机（共享 CPU，见「六、局限」） |
| Python | 3.12.13 |
| 应用 | Flask 3.0.3 / SQLAlchemy 2.0.30 / gunicorn 22.0.0（sync worker） |
| 缓存 | 无 Redis（C1）／Redis 8.0.2（C2，`127.0.0.1:6390`） |
| 数据库 | SQLite 3.46.1（独立库，`journal_mode=delete`，tmpfs） |
| 数据规模 | 压测栏目 `stress-news` **20,000 篇**已发布文章（正文约 2KB HTML，`sort_order`/`published_at` 分散近一年）+ 演示数据 10 篇，库文件 82MB |
| 反向代理 | 无（gunicorn 直接对外；未启用 nginx） |
| 其它 | `ZHYCMS_ENV=production`、`ZHYCMS_SCHEDULER_ENABLED=0`、`ZHYCMS_TRUSTED_PROXY_COUNT=0` |

## 三、测试方法

| 项 | 说明 |
| --- | --- |
| 压测工具 | ① 仓库自带 `scripts/bench_http.py`（线程 + requests）；② 临时 gevent 版 `loadgen.py`（协程；未入库，用于交叉验证；其可复用形态见 `scripts/bench_loadgen.py`，指标口径一致） |
| 交叉验证 | 首页场景两种客户端 QPS 偏差 ≤5%，排除客户端瓶颈 |
| 场景 | A 首页 `/`（页面缓存命中）；B 栏目列表 `/column/<slug>?page=2`（**关闭页面缓存**，直达 DB + 渲染）；C 文章详情（**关闭页面缓存**）；D 只读 API `/api/v1/columns`；E 静态 CSS；F 404 路径 |
| 部署形态 | **C1**：`gunicorn -w 1`、无 Redis；**C2**：`gunicorn -w 4` + Redis（推荐生产形态） |
| 并发与时长 | 并发 **10** 与 **50**；每轮预热 3s（不计入）后正式压 20s |
| 重复次数 | A/B/D 各跑 2 次取更稳一次（重复运行 QPS 偏差 ≤4%），C/E/F 单次 |
| 指标 | QPS、mean、p50/p95/p99、错误率（HTTP ≥400 计为错误）、服务端 CPU（读 `/proc/<pid>/stat`）、RSS |

> 说明：B/C 关闭页面缓存，是为了暴露数据库与模板渲染的真实成本；A 保留缓存以反映真实访客命中路径。

## 四、测试结果

### 4.1 主表（C1：单 worker 无 Redis）

| 场景 | 并发 | QPS | mean | p50 | p95 | p99 | 5xx |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A 首页（缓存命中） | 10 | 155.2 | 64.3 | 63.9 | 82.6 | 141.1 | 0 |
| A 首页（缓存命中） | 50 | 148.2 | 334.5 | 339.9 | 420.3 | 433.5 | 0 |
| B 栏目列表 | 10 | 58.6 | 170.2 | 166.9 | 238.5 | 274.4 | 0 |
| B 栏目列表 | 50 | 58.8 | 831.0 | 846.5 | 941.0 | 954.0 | 0 |
| C 文章详情 | 10 | 34.7 | 286.2 | 291.8 | 330.4 | 400.8 | 0 |
| C 文章详情 | 50 | 34.0 | 1418.4 | 1462.7 | 1552.2 | 1644.6 | 0 |
| D 只读 API | 10 | 140.1 | 71.2 | 67.6 | 139.2 | 149.5 | 0 |
| D 只读 API | 50 | 138.5 | 357.8 | 351.2 | 429.5 | 434.1 | 0 |
| E 静态 CSS | 10 | 146.2 | 68.3 | 61.9 | 134.5 | 144.4 | 0 |
| E 静态 CSS | 50 | 149.7 | 330.6 | 318.5 | 401.4 | 477.1 | 0 |
| F 404 | 10 | 84.8 | 117.7 | 111.9 | 199.6 | 214.6 | 0 |
| F 404 | 50 | 87.5 | 565.1 | 565.1 | 647.4 | 660.1 | 0 |

### 4.2 主表（C2：4 worker + Redis）

| 场景 | 并发 | QPS | mean | p50 | p95 | p99 | 5xx |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A 首页（缓存命中） | 10 | 378.7 | 26.4 | 25.1 | 36.3 | 48.0 | 0 |
| A 首页（缓存命中） | 50 | 371.9 | 133.7 | 130.8 | 170.7 | 209.2 | 0 |
| B 栏目列表 | 10 | 157.9 | 63.2 | 62.4 | 80.7 | 100.9 | 0 |
| B 栏目列表 | 50 | 157.1 | 315.9 | 317.6 | 383.5 | 412.4 | 0 |
| C 文章详情 | 10 | 93.9 | 106.2 | 104.5 | 138.8 | 186.6 | 0 |
| C 文章详情 | 50 | 90.5 | 543.2 | 549.1 | 621.4 | 712.5 | 0 |
| D 只读 API | 10 | 360.2 | 27.7 | 26.0 | 38.9 | 62.5 | 0 |
| D 只读 API | 50 | 367.4 | 135.7 | 132.5 | 178.9 | 211.3 | 0 |
| E 静态 CSS | 10 | 377.7 | 26.5 | 24.7 | 37.3 | 56.8 | 0 |
| E 静态 CSS | 50 | 391.8 | 127.3 | 125.1 | 175.8 | 226.2 | 0 |
| F 404 | 10 | 209.0 | 47.7 | 45.6 | 63.4 | 152.0 | 0 |
| F 404 | 50 | 209.4 | 237.4 | 232.5 | 300.6 | 336.0 | 0 |

> 延迟单位 ms。F 场景的响应是预期的 404，压测脚本按「HTTP ≥400 即错误」统计，因此其「错误率 100%」为口径问题；**全矩阵 5xx、超时、连接错误均为 0**。

### 4.3 扩展性（C2 ÷ C1）

| 场景 | A | B | C | D | E | F |
| --- | --- | --- | --- | --- | --- | --- |
| 4 worker 相对单 worker 吞吐倍数 | 2.44× | 2.70× | 2.70× | 2.57× | 2.58× | 2.47× |

4 个 sync worker 在 8 vCPU 上只拿到 2.4–2.7 倍，说明**存在明显的共享/固定开销**（见 5.1）。

### 4.4 复合索引收益（C2 形态，场景 B，缓存关闭）

| 状态 | 并发 10 | 并发 50 |
| --- | --- | --- |
| 有 `ix_articles_list_query` | 148.9 QPS / p95 90.9ms | 149.9 QPS / p95 397ms |
| `DROP INDEX` 后 | **25.8 QPS / p95 477.7ms** | **26.0 QPS / p95 2030.8ms** |
| 恢复索引后复核 | 150.6 QPS / p95 86.6ms | 151.3 QPS / p95 388ms |

**收益：QPS 约 5.8 倍，p95 改善约 5.2 倍**（并发 50 时 p95 从 2.0s 降到 0.4s）。该索引为 v3.4.1 迁移 `0022` 新增，验证了 P2-3 的优化结论。

## 五、资源占用与稳定性

### 5.1 CPU / 内存

| 形态 | worker CPU（均值 / 峰值） | 内存 |
| --- | --- | --- |
| C1（1 worker） | 92.5%–94.4% / 102%–104%（单核跑满） | master 27MB + worker 132–138MB |
| C2（4 worker） | 合计 358%–373% / 约 400%（4 核跑满） | 合计 RSS 583–607MB，无持续增长 |

### 5.2 稳定性

- 全矩阵 **0 个 5xx、0 个超时、0 个连接错误**，并发 10→50 时错误率不变，仅延迟随排队上升（p95 放大 2.5–5 倍）。
- gunicorn 日志中 `grep -i "error|traceback|exception"` 仅有 6 行**测试脚本自身 `SIGTERM` 停服**记录，无 traceback、无 `database is locked`。

### 5.3 瓶颈判断

1. **每请求约 10ms 的固定 CPU 开销是首要瓶颈**：C2 下 13KB 缓存首页、232KB 静态 CSS、1.9KB JSON API 三种负载同样卡在 367–392 QPS（4 核 100% → 9.5–10.5ms/请求），说明成本在公共链路（请求钩子、`Setting` 逐键读取、站点与语言解析、CSP nonce、安全响应头、模板全局变量注入），而不是业务渲染或数据量。
2. **多 worker 扩展性不足（2.4–2.7×）**：双客户端并发仅带来 +5% 吞吐，排除客户端瓶颈；差距来自 worker 间共享资源与每请求重复初始化。
3. **文章详情最重**：单 worker 34.7 QPS（单请求 26–29ms），叠加浏览量累加、最新 8 篇、上一篇/下一篇、字段值 `selectinload` 与 2KB 正文渲染。
4. **页面缓存有效但仍有固定成本**：未缓存首页单请求约 117.9ms（≈8.5 QPS），缓存后 155 QPS（单 worker 约 18 倍）；缓存命中后仍要付约 10ms 公共链路成本。
5. **静态资源由 Flask 直供**：`/static/*` 走 Python 进程，生产环境应由 nginx 直接分发（可整段绕过上述固定成本）。
6. SQLite 读路径未出现写锁问题（浏览量按阈值批量回写），**写路径未纳入本次测试**。

## 六、局限（解读数据前必读）

1. **同机压测**：客户端与服务端共享 8 vCPU，QPS 为保守下限；生产多机部署应更高，但**不能把本表当作容量承诺**。
2. **SQLite + tmpfs**：读性能优于常见机械盘/网络盘，且不支持并发写；MySQL/PostgreSQL/openGauss 等真实数据库的写路径与复杂查询未覆盖。
3. **无 nginx**：生产形态下静态资源、缓冲、连接复用由 nginx 承担，会显著改变（提高）静态与缓存页面吞吐。
4. **只测读路径**：未覆盖后台登录、内容编辑保存、导入导出、备份、搜索重建等写/重负载场景。
5. 未启用 gevent worker；`-w 4` 为 sync worker 形态。

## 七、优化建议（按投入产出排序）

1. **静态资源交给 nginx**（最高收益、零代码风险）：`location /static/` 直接 `try_files`，压测中该类请求约占总固定成本的 1/3 以上。
2. **削减每请求固定开销**：`Setting` 值做进程内短 TTL 缓存（一次请求内只读一次）、CSP nonce 与安全头按请求预计算复用、站点/语言解析结果缓存到 `g` 或 Flask-Caching。目标把约 10ms/请求降到 3–5ms，可直接翻倍吞吐。
3. **文章详情页查询收敛**：最新 8 篇、上下篇、字段值合并为更少的查询（或在页面缓存命中时跳过），详情页是当前最慢的可缓存路径。
4. **生产用 4 worker + Redis 并前置 nginx**：本报告中 C2 的 2.4–2.7× 扩展比说明再堆 worker 收益有限，应优先做 2、3 项，再按 CPU 利用率横向扩容实例（Redis 共享缓存/限流/调度锁已具备）。
5. **数据库侧**：真实数据库上补一轮写路径与大数据量（≥10 万篇）压测；SQLite 部署可评估 `journal_mode=WAL`。
6. **把压测纳入发布验收**：`scripts/bench_suite.py`（造数配合 `scripts/bench_seed.py`）已随仓库分发，建议在发布检查中固定跑 A/B/C 三个场景并与本报告基线对比（回归超过 20% 需排查）。

## 八、复现步骤

仓库自带三个可复用的压测脚本（只依赖标准库与项目自身依赖，无需额外安装）：

| 脚本 | 职责 | 关键参数 |
| --- | --- | --- |
| `scripts/bench_seed.py` | 造数：确保栏目存在并批量写入已发布文章（幂等，`--clean` 重建） | `--articles` / `--slug` / `--clean` / `--db-uri` / `--api-token` |
| `scripts/bench_loadgen.py` | 压测客户端：`http.client` + 线程池 keep-alive，多 URL 轮询 | `--url`（可重复）/ `--concurrency` / `--duration` / `--warmup` / `--json` |
| `scripts/bench_suite.py` | 场景编排：A–F × 并发矩阵，输出 Markdown + JSON（不管理 gunicorn/Redis） | `--base-url` / `--scenarios` / `--concurrency` / `--no-page-cache` / `--output` |

### 8.1 快速自测（5,000 篇，单机约 1 分钟）

```bash
# 1. 独立环境（不污染仓库 instance/）
export ZHYCMS_DB_URI=sqlite:////tmp/bench/zhycms.db
export ZHYCMS_ENV=production
export ZHYCMS_SECRET_KEY=$(openssl rand -hex 32)
export ZHYCMS_SCHEDULER_ENABLED=0

# 2. 造数：空库会自动补默认设置、演示数据与随机口令的压测管理员
.venv/bin/python scripts/bench_seed.py --articles 5000 \
    --api-token bench-token-0123456789abcdef

# 3. 启动服务（自测用 2 worker；同时可访问 http://127.0.0.1:5077/column/stress-news）
.venv/bin/gunicorn -w 2 -b 127.0.0.1:5077 wsgi:app

# 4. 编排 A–F（并发 10、每档 10s、预热 2s），结果写入 ./bench_report.md
.venv/bin/python scripts/bench_suite.py --base-url http://127.0.0.1:5077 \
    --concurrency 10 --duration 10 --warmup 2 \
    --api-token bench-token-0123456789abcdef
```

### 8.2 正式复现（20,000 篇，本报告数据口径）

```bash
export ZHYCMS_DB_URI=sqlite:////tmp/bench/zhycms.db
export ZHYCMS_ENV=production
export ZHYCMS_SECRET_KEY=$(openssl rand -hex 32)
export ZHYCMS_SCHEDULER_ENABLED=0

# 1. 造数（约 2 秒写入 2 万篇；重复执行只补齐到 --articles，--clean 先清空重建）
.venv/bin/python scripts/bench_seed.py --articles 20000 \
    --api-token bench-token-0123456789abcdef

# 2. 启动服务：C2 = 4 worker + Redis；C1 则 `-w 1` 且去掉 REDIS_URL
redis-server --port 6390 --save '' --appendonly no --daemonize yes
REDIS_URL=redis://127.0.0.1:6390/0 .venv/bin/gunicorn -w 4 -b 127.0.0.1:5055 wsgi:app

# 3. 全场景 × 并发 10/50，每档 20s、预热 3s（A/E 走缓存命中路径）
.venv/bin/python scripts/bench_suite.py --base-url http://127.0.0.1:5055 \
    --concurrency 10,50 --duration 20 --warmup 3 \
    --api-token bench-token-0123456789abcdef \
    --output bench_report.md --json bench_report.json

# 4. 复现 B/C 的「页面缓存关闭」口径：脚本临时置空 cache_enable，结束自动恢复
#    （该开关作用于 ZHYCMS_DB_URI 指向的库，必须与服务端同库）
.venv/bin/python scripts/bench_suite.py --base-url http://127.0.0.1:5055 \
    --concurrency 10,50 --duration 20 --warmup 3 --scenarios b,c --no-page-cache \
    --api-token bench-token-0123456789abcdef --output bench_report_nocache.md

# 5. 复合索引对比（场景 B、缓存关闭）——SQLite 示例
sqlite3 /tmp/bench/zhycms.db 'DROP INDEX ix_articles_list_query;'    # 再压 B
sqlite3 /tmp/bench/zhycms.db 'CREATE INDEX ix_articles_list_query ON articles(site_id, column_id, status, is_deleted, sort_order, published_at);'
```

> 说明：
> - 场景 C 的文章 id 与场景 E 的 CSS 路径由 `bench_suite.py` 自动从列表页/首页 HTML 解析，也可用 `--article-id` 指定；素材缺失时该场景自动跳过。
> - 场景 D 需要 `X-API-Token`：先 `bench_seed.py --api-token <token>` 写入，再用同一值传给 `bench_suite.py --api-token`；未配置时 `/api/v1/columns` 按 fail-closed 返回 401（属预期，非故障）。
> - 单场景快速测量也可直接用客户端脚本（可重复 `--url` 轮询）：
>   `.venv/bin/python scripts/bench_loadgen.py --url http://127.0.0.1:5055/ --concurrency 50 --duration 20 --warmup 3`
> - 错误率按「HTTP ≥400 即错误」统计，F 场景与未带 token 的 D 场景错误率为口径问题；判断真实故障请看 5xx 列与错误样例。
> - 压测原始数据（42 次测量、118 个日志，含 `/proc` CPU 采样）为本次测试的临时产物，未入库；上表命令 + 三个脚本即可完整复现本报告。
