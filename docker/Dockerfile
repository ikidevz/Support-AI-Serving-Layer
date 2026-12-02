# Retrieval API image (optional: the pipeline itself runs directly on your machine with python3 sai.py).
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY sai.py ./
COPY src ./src
COPY config ./config
COPY sql ./sql
COPY data ./data
COPY scripts ./scripts
ENV PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["python3", "sai.py", "api"]
