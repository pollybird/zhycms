# ============================================================
# zhycms Dockerfile（多阶段构建）
# 用法：docker build -t zhycms .
# 运行：docker compose --profile mysql up -d
# ============================================================

# ---- Stage 1: Builder ----
FROM python:3.12-slim AS builder

# pip 镜像源（默认官方 PyPI；国内构建可覆盖：
#   docker build --build-arg PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple -t zhycms .）
ARG PIP_INDEX_URL=https://pypi.org/simple
ENV PIP_INDEX_URL=${PIP_INDEX_URL}

# apt 镜像源（默认官方 deb.debian.org；国内构建可覆盖，例：
#   --build-arg APT_MIRROR=mirrors.tuna.tsinghua.edu.cn
# 兼容 bookworm 的 sources.list 与 trixie 的 deb822 debian.sources 两种格式）
ARG APT_MIRROR=
RUN if [ -n "$APT_MIRROR" ]; then \
      for f in /etc/apt/sources.list /etc/apt/sources.list.d/debian.sources; do \
        [ -f "$f" ] && sed -i "s|deb.debian.org|${APT_MIRROR}|g; s|security.debian.org|${APT_MIRROR}|g" "$f"; \
      done; \
    fi

# 安装编译依赖
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential libmagic-dev libpq-dev default-libmysqlclient-dev pkg-config \
    && rm -rf /var/lib/apt/lists/*

# 创建虚拟环境并安装依赖
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

WORKDIR /build
COPY requirements.txt requirements-prod.txt requirements-prod.lock ./
# 核心依赖 + 生产依赖（gunicorn / gevent，Docker 运行时需要）
# v3.4.1：改用带哈希的锁文件安装，固定传递依赖版本，避免构建期解析到不同版本。
# 重新生成：uv pip compile requirements.txt requirements-prod.txt --universal \
#   --python-version 3.10 --generate-hashes -o requirements-prod.lock
RUN pip install --no-cache-dir --timeout 60 --retries 5 --require-hashes -r requirements-prod.lock

# openGauss 官方 psycopg2 驱动（v3.3.0，可选；默认不安装）
# 仅 :opengauss 镜像通过 --build-arg INSTALL_OPENGAUSS_DRIVER=1 打入。
# 预编译包内含 openGauss 版 libpq；删除其自带 libstdc++ / libssl / libcrypto，
# 改用系统库：否则 LD_LIBRARY_PATH 会让 Python _ssl 加载旧 OpenSSL 而启动失败。
ARG INSTALL_OPENGAUSS_DRIVER=0
ARG OPENGAUSS_PY_URL=https://opengauss.obs.cn-south-1.myhuaweicloud.com/7.0.0/openEuler22.03/x86/openGauss-Python-7.0.0-openEuler22.03-x86_64.tar.gz
RUN mkdir -p /opt/ogpython \
    && if [ "$INSTALL_OPENGAUSS_DRIVER" = "1" ]; then \
         for i in 1 2 3; do \
           python -c "import os, socket, tarfile, urllib.request; \
             socket.setdefaulttimeout(60); \
             url=os.environ['OPENGAUSS_PY_URL']; \
             print('Downloading openGauss driver:', url); \
             urllib.request.urlretrieve(url, '/tmp/ogpy.tar.gz'); \
             tarfile.open('/tmp/ogpy.tar.gz').extractall('/opt/ogpython')" && break; \
           echo "openGauss driver download failed (attempt $i), retrying..."; sleep 5; \
         done; \
         test -d /opt/ogpython/psycopg2 ; \
         SITE="$(python -c 'import site; print(site.getsitepackages()[0])')" ; \
         pip uninstall -y psycopg2 psycopg2-binary || true ; \
         rm -rf "$SITE/psycopg2" "$SITE/psycopg2_binary.libs" ; \
         cp -r /opt/ogpython/psycopg2 "$SITE/psycopg2" ; \
         rm -f /opt/ogpython/lib/libstdc++.so.6 \
               /opt/ogpython/lib/libssl.so.3 \
               /opt/ogpython/lib/libcrypto.so.3 ; \
       fi

# pkuseg 中文分词模型预热（v3.1.4）：构建期下载并解压，运行期完全离线。
# 默认 GitHub Releases；国内构建可覆盖为镜像前缀地址，例：
#   --build-arg PKUSEG_MODEL_URL=https://ghfast.top/https://github.com/explosion/spacy-pkuseg/releases/download/v0.0.26/spacy_ontonotes.zip
# 注意：spacy-pkuseg 仅在 zip 缺失时才自行下载并解压，因此 zip 与解压目录需同时预置。
ARG PKUSEG_MODEL_URL=https://github.com/explosion/spacy-pkuseg/releases/download/v0.0.26/spacy_ontonotes.zip
RUN for i in 1 2 3; do \
      python -c "import os, socket, sys, zipfile, urllib.request; \
        socket.setdefaulttimeout(60); \
        os.makedirs('/opt/pkuseg/spacy_ontonotes', exist_ok=True); \
        print('Downloading pkuseg model:', sys.argv[1]); \
        urllib.request.urlretrieve(sys.argv[1], '/opt/pkuseg/spacy_ontonotes.zip'); \
        zipfile.ZipFile('/opt/pkuseg/spacy_ontonotes.zip').extractall('/opt/pkuseg/spacy_ontonotes'); \
        print('pkuseg model ready at /opt/pkuseg/spacy_ontonotes')" "$PKUSEG_MODEL_URL" && break; \
      echo "pkuseg model download failed (attempt $i), retrying..."; sleep 5; \
    done && test -f /opt/pkuseg/spacy_ontonotes.zip

# ---- Stage 2: Runtime ----
FROM python:3.12-slim

# OCI 镜像元数据（v3.4.1）：许可证写入镜像配置，Docker Hub / GHCR 等可直接读取，
# 本地 docker build 的镜像与 CI 构建的镜像保持一致（CI 还会补 version/revision 标签）。
LABEL org.opencontainers.image.title="ZhyCMS" \
      org.opencontainers.image.description="多站点内容管理系统（Flask + SQLAlchemy）" \
      org.opencontainers.image.source="https://github.com/pollybird/zhycms" \
      org.opencontainers.image.url="https://github.com/pollybird/zhycms" \
      org.opencontainers.image.licenses="MulanPSL-2.0"

# apt 镜像源（同 builder，国内构建：--build-arg APT_MIRROR=mirrors.tuna.tsinghua.edu.cn）
ARG APT_MIRROR=
RUN if [ -n "$APT_MIRROR" ]; then \
      for f in /etc/apt/sources.list /etc/apt/sources.list.d/debian.sources; do \
        [ -f "$f" ] && sed -i "s|deb.debian.org|${APT_MIRROR}|g; s|security.debian.org|${APT_MIRROR}|g" "$f"; \
      done; \
    fi

# 安装运行时系统依赖（gosu：entrypoint 以 root 修正挂载目录属主后降权到 uid 1000）
# INSTALL_PG_CLIENT=1 时额外安装 PostgreSQL 客户端（pg_dump / psql），
# 仅 :polardb 镜像变体使用；Debian bookworm 默认提供 15.x，与 PolarDB-PG 15 对齐。
ARG INSTALL_PG_CLIENT=0
RUN apt-get update && apt-get install -y --no-install-recommends \
    libmagic1 libpq5 default-mysql-client gosu \
    && if [ "$INSTALL_PG_CLIENT" = "1" ]; then \
         apt-get install -y --no-install-recommends postgresql-client; \
       fi \
    && rm -rf /var/lib/apt/lists/*

# 复制虚拟环境
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
ENV PYTHONUNBUFFERED=1
ENV ZHYCMS_ENV=production

# openGauss 驱动运行库（未启用驱动时 /opt/ogpython/lib 不存在，配置无副作用）
COPY --from=builder /opt/ogpython /opt/ogpython
ENV LD_LIBRARY_PATH=/opt/ogpython/lib

# 复制 pkuseg 分词模型（v3.1.4 预热，运行期离线可用；root 所有、应用只读）
COPY --from=builder /opt/pkuseg /opt/pkuseg
ENV PKUSEG_HOME=/opt/pkuseg

WORKDIR /app

# 复制应用代码
COPY . /app/

# 演示图片暂存（volume 挂载 uploads/ 时会遮盖，entrypoint 负责拷回）
RUN cp -r /app/app/static/uploads/demo /opt/demo-stash

# 创建非 root 用户
RUN groupadd -r zhycms && useradd -r -g zhycms -u 1000 -s /sbin/nologin zhycms \
    && mkdir -p /app/instance/cache /app/instance/backups /app/instance/image_cache \
       /app/instance/search_index \
    && chown -R zhycms:zhycms /app/instance /app/app/static/uploads

# 编译翻译文件（.po → .mo）
RUN python -m babel.messages.frontend compile -d app/translations || true \
    && for d in plugins/*/translations; do \
        [ -d "$d" ] && python -m babel.messages.frontend compile -d "$d" || true; \
    done

EXPOSE 5000

# 容器以 root 启动，entrypoint.sh 修正挂载目录属主后通过 gosu 降权到 uid 1000 运行应用
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:5000/healthz').read()" || exit 1

ENTRYPOINT ["./docker/entrypoint.sh"]
# 通过 shell 形式支持 GUNICORN_WORKERS 环境变量（compose / .env 可调）
# v3.4.1：默认 1 个 worker —— 未配置 REDIS_URL 时多 worker 会让定时任务重复执行，
# 需要多 worker 请同时启用 Redis 并显式设置 GUNICORN_WORKERS。
CMD ["sh", "-c", "exec gunicorn -w ${GUNICORN_WORKERS:-1} -b 0.0.0.0:5000 --timeout 120 wsgi:app"]
