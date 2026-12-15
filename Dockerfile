# 国内网络优化：通过 build args 切换镜像源
# 默认使用阿里云镜像，海外环境可传 --build-arg PIP_INDEX_URL=https://pypi.org/simple
ARG APT_MIRROR=mirrors.aliyun.com
ARG PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/

FROM python:3.12-slim

ARG APT_MIRROR
ARG PIP_INDEX_URL

WORKDIR /app

RUN sed -i "s|deb.debian.org|${APT_MIRROR}|g" /etc/apt/sources.list.d/debian.sources && \
    apt-get update && \
    apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml .
# BuildKit 缓存 pip 下载：网络抖动时重建不必全量重下，且不写入镜像层
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -i ${PIP_INDEX_URL} --trusted-host $(echo ${PIP_INDEX_URL} | sed 's|https://||;s|/.*||') -e ".[dev]"

COPY app/ app/
COPY web/ web/
COPY scripts/ scripts/
COPY .env.example .

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
