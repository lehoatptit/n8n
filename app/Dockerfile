FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core fontconfig && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY autopost ./autopost
RUN useradd -u 10001 -m app && mkdir -p /data && chown app /data
USER app
ENV PYTHONUNBUFFERED=1
HEALTHCHECK CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/health')"
CMD ["python", "-m", "autopost.web"]
