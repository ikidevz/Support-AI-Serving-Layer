FROM python:3.15-slim
RUN pip install --no-cache-dir "minilake>=1.9"
ENV MINILAKE_JOB_EXECUTOR=subprocess MINILAKE_SPARK_PREWARM=0
EXPOSE 8000
CMD ["minilake", "--host", "0.0.0.0", "--port", "8000"]
