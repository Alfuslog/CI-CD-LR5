FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FOODFLOW_DATA_DIR=/app/data

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY services ./services
RUN mkdir -p /app/data

EXPOSE 8080

CMD ["uvicorn", "services.host:app", "--host", "0.0.0.0", "--port", "8080"]
