FROM python:3.12-slim
RUN pip install --no-cache-dir psycopg2-binary==2.9.10
WORKDIR /app
COPY sync.py restore.py ./
CMD ["python", "-u", "sync.py"]
