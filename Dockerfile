# Dashboard image: serves a report.json mounted at /data. No cloud credentials inside.
FROM python:3.12-slim
RUN useradd --uid 10001 --no-create-home app
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY costview ./costview
USER 10001
EXPOSE 8080
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz')"
ENTRYPOINT ["python", "-m", "costview", "serve", "--host", "0.0.0.0", "--report", "/data/report.json"]
