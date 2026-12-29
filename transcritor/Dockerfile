# Transcritor: repasse do MCP com transcrição de áudio e vídeo.
FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

# Usuário sem privilégios; /data nasce com esse dono para o volume herdar.
RUN useradd --system --uid 10001 --no-create-home transcritor \
 && mkdir /data && chown transcritor:transcritor /data

COPY transcritor /app/transcritor
WORKDIR /app
USER transcritor
EXPOSE 8080 8081
CMD ["python", "-m", "transcritor"]
