ARG BUILD_FROM
FROM ${BUILD_FROM}

RUN apk add --no-cache python3 py3-pip \
    && python3 -m pip install --no-cache-dir --break-system-packages \
        fastapi==0.115.6 \
        uvicorn==0.34.0 \
        aiosqlite==0.20.0 \
        httpx==0.28.1

WORKDIR /opt/wallet

COPY app/ /opt/wallet/app/
COPY www/ /opt/wallet/www/
COPY run.sh /run.sh

RUN chmod a+x /run.sh

CMD ["/run.sh"]
