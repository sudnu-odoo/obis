# The Odoo runtime image of one Odoo series: Python, Odoo's libraries and wkhtmltopdf.
# It holds no Odoo code: the app mounts the source (Community and Enterprise) and the
# client's modules read-only at /odoo when it starts a container.
#
# The build context holds this file and the series' Odoo `requirements.txt`; the app
# builds it that way from the downloaded source when no published image exists:
#
#   cp <odoo>/requirements.txt . && docker build --build-arg VERSION=19.0 \
#       --build-arg UBUNTU=noble -t odoo-ai-runtime:19.0-r$(cat REVISION) .
#
# Ubuntu per series, as Odoo builds it: 16.0 and 17.0 on jammy (Python 3.10),
# 18.0 and newer on noble (Python 3.12).
ARG UBUNTU=noble
FROM ubuntu:${UBUNTU}

COPY requirements.txt /tmp/requirements.txt

ARG VERSION=19.0
ARG UBUNTU
ARG WKHTMLTOPDF=0.12.6.1-3

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    PIP_NO_CACHE_DIR=1 \
    PATH=/opt/venv/bin:$PATH

# Compilers only for the requirements without wheels; removed in the same layer.
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends \
        ca-certificates curl python3 python3-venv python3-dev build-essential \
        libpq-dev libldap2-dev libsasl2-dev libxml2-dev libxslt1-dev libjpeg-dev zlib1g-dev \
        postgresql-client fonts-noto-cjk fontconfig xfonts-75dpi xfonts-base libxrender1 libxext6; \
    curl -fsSL -o /tmp/wkhtmltox.deb \
        "https://github.com/wkhtmltopdf/packaging/releases/download/${WKHTMLTOPDF}/wkhtmltox_${WKHTMLTOPDF}.jammy_$(dpkg --print-architecture).deb"; \
    apt-get install -y --no-install-recommends /tmp/wkhtmltox.deb; \
    rm /tmp/wkhtmltox.deb; \
    python3 -m venv /opt/venv; \
    # Odoo pins gevent 21.8.0 for jammy, which predates Python 3.10 and no longer builds.
    sed -i 's/gevent==21.8.0/gevent==21.12.0/' /tmp/requirements.txt; \
    # Odoo 16.0 to 18.0 import pkg_resources, which setuptools 81 removed.
    pip install --upgrade pip wheel "setuptools<81"; \
    pip install -r /tmp/requirements.txt; \
    python3 -c "import babel, lxml, psycopg2, werkzeug, PIL, pkg_resources"; \
    rm /tmp/requirements.txt; \
    apt-get purge -y build-essential python3-dev; \
    apt-get autoremove -y; \
    rm -rf /var/lib/apt/lists/*

LABEL org.opencontainers.image.title="Odoo AI runtime ${VERSION}" \
      org.opencontainers.image.description="Python and Odoo's libraries for Odoo ${VERSION}, without Odoo code"

WORKDIR /odoo
EXPOSE 8069
