# Python 3.13 is the validated container baseline; CI separately verifies package compatibility on 3.12-3.14.
FROM python:3.13-slim@sha256:bf44cdfcb76cd3b41e879bc058fc37ec5872002ccfde7fcb765e218cde0cd79c
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get -o Acquire::Retries=0 update \
    && apt-get -o Acquire::Retries=0 install -y --no-install-recommends apt ca-certificates curl zlib1g libzstd1 openssl libssl3t64 openssl-provider-legacy libc-bin libc6 login.defs passwd \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' libzstd1)" ge 1.5.7+dfsg-1+deb13u1 \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' openssl)" ge 3.5.10-1~deb13u1 \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' libssl3t64)" ge 3.5.10-1~deb13u1 \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' openssl-provider-legacy)" ge 3.5.10-1~deb13u1 \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' libc-bin)" ge 2.41-12+deb13u6 \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' libc6)" ge 2.41-12+deb13u6 \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' login.defs)" ge 1:4.17.5-0+deb13u1 \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' passwd)" ge 1:4.17.5-0+deb13u1 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md LICENSE constraints.txt ./
COPY clearparcel ./clearparcel
COPY config/example_sources.json ./config/example_sources.json
ARG WATCHTOWER_BUILD_REVISION=""
ARG WATCHTOWER_BUILD_ENVIRONMENT="development"
# Preview and production images must carry the full source revision.
RUN python -c "import json,os,re,pathlib; r=os.environ['WATCHTOWER_BUILD_REVISION']; e=os.environ['WATCHTOWER_BUILD_ENVIRONMENT']; assert not r or re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}',r), 'Invalid source revision'; assert e in ('preview','production','development'), 'Invalid build environment'; assert r or e == 'development', 'Preview and production builds require WATCHTOWER_BUILD_REVISION'; pathlib.Path('clearparcel/datawatch/build_info.json').write_text(json.dumps({'revision':r,'environment':e}),encoding='utf-8')"
RUN pip install --no-cache-dir --constraint constraints.txt ".[gcs,pdf]" \
    && python -m pip uninstall -y pip setuptools
USER 65532:65532
ENTRYPOINT ["watchtower"]
CMD ["--config","config/example_sources.json","cloud-job"]
