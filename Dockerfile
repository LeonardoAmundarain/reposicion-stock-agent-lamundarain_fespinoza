FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends curl gosu && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 appuser
COPY requirements.txt ./
RUN pip install --upgrade pip \
    && pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu \
    && pip install -r requirements.txt
# El modelo de embeddings queda dentro de la imagen: el agente arranca sin descargarlo.
# Si cambias EMBEDDING_MODEL, cambia también este nombre.
ENV HF_HOME=/opt/huggingface
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2')" \
    && chown -R appuser:appuser /opt/huggingface
ENV HF_HUB_OFFLINE=1
COPY . .
COPY docker/agent/entrypoint.sh /usr/local/bin/stock-agent-entrypoint
RUN chmod 0755 /usr/local/bin/stock-agent-entrypoint && mkdir -p /app/runtime/sqlite /app/runtime/chroma /app/runtime/queue \
    && chown -R appuser:appuser /app/runtime

EXPOSE 8501
USER appuser
ENTRYPOINT ["stock-agent-entrypoint"]
CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
HEALTHCHECK --interval=20s --timeout=5s --start-period=120s --retries=5 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=3)"
