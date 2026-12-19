FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements-runtime.txt .
RUN pip install --no-cache-dir -r requirements-runtime.txt && useradd -u 10001 -m worker && mkdir data && chown worker data
COPY hazardwatch/ hazardwatch/
COPY deploy/run.sh /app/run.sh
USER worker
ENTRYPOINT ["sh", "/app/run.sh"]
CMD ["quality"]
