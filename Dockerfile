# 'python:3.11-slim' (etiketsiz sürüm) trixie'ye kaymış durumda ve bazı ağlarda
# deb.debian.org bu suite için 403/imzasız hata veriyor. Sağlam duran bookworm'a sabitlendi.
FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/data \
    TZ=Europe/Istanbul

# pyads Linux'ta kendi ADS router'ını derler; kaleido 0.2.1 için libnss/fontlar gerekli
# deb.debian.org'un Fastly CDN'i düz HTTP isteklerini 403 ile reddediyor (mirror ağı artık
# yalnız HTTPS'i destekliyor) -> kaynak listelerini https'e çeviriyoruz.
# Acquire::Retries: geçici mirror/ağ hatalarında otomatik yeniden dener.
RUN sed -i -e 's|http://deb.debian.org|https://deb.debian.org|g' \
           -e 's|http://security.debian.org|https://security.debian.org|g' \
           /etc/apt/sources.list /etc/apt/sources.list.d/*.sources 2>/dev/null || true \
    && apt-get update -o Acquire::Retries=5 && apt-get install -y --no-install-recommends \
        build-essential tzdata fonts-dejavu-core libnss3 libexpat1 curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && apt-get purge -y build-essential && apt-get autoremove -y

COPY . .
RUN python samples/generate_samples.py \
    && useradd -r -u 1000 app && mkdir -p /data && chown -R app /data /app
USER app

EXPOSE 8000
VOLUME ["/data"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD curl -fsS http://localhost:8000/healthz || exit 1

# Tek worker: PLC okuyucu ve canlı durum süreç içi paylaşılır
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--ws-ping-interval", "20"]
