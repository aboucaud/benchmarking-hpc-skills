FROM python:3.13-slim

ARG LIGHTCONE_COMMIT=229bcc5d282634e09e251ec5195115251b1cbb63

ENV DEBIAN_FRONTEND=noninteractive \
    MPLBACKEND=Agg \
    MPLCONFIGDIR=/tmp/matplotlib \
    PYTHONDONTWRITEBYTECODE=1

RUN apt-get update && apt-get install -y --no-install-recommends \
        git \
        procps \
        time \
    && rm -rf /var/lib/apt/lists/*

RUN python -m pip install --no-cache-dir \
        astra-tools==0.2.13 \
        jsonschema==4.24.0 \
        matplotlib==3.10.3 \
        numpy==2.2.6 \
        pytest==8.4.1 \
        scipy==1.16.0 \
        uv==0.11.11 \
        "git+https://github.com/LightconeResearch/lightcone-cli.git@${LIGHTCONE_COMMIT}"

# The async skill uses this exact uvx command. Populate uv's cache while the
# image can reach the package index, then make accidental runtime access fail.
RUN uvx astra-tools@0.2.13 --help >/dev/null
ENV UV_NO_NETWORK=1

RUN mkdir -p /root/.lightcone \
    && printf '%s\n' \
        'container:' \
        '  runtime: none' \
        'slurm:' \
        '  account: null' \
        '  time_padding: 1.5' \
        > /root/.lightcone/config.yaml

COPY project /root/snae
WORKDIR /root/snae
