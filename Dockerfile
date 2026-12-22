FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY routewise routewise
COPY config config
COPY evals/cache evals/cache
COPY evals/results evals/results
RUN useradd -m gateway && mkdir -p /data && chown gateway /data
USER gateway
ENV ROUTEWISE_DB=/data/routewise.db
EXPOSE 8401
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8401/api/health')"
CMD ["uvicorn", "routewise.app:app", "--host", "0.0.0.0", "--port", "8401"]
