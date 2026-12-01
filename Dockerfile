FROM python:3.12-slim AS offline
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN useradd --create-home --uid 10001 ops && mkdir -p /home/ops/.cache/huggingface && chown -R ops:ops /home/ops/.cache
COPY opsrag ./opsrag
COPY evals ./evals
COPY data ./data
COPY web ./web
USER ops
EXPOSE 8080
CMD ["python", "-m", "opsrag", "--offline", "serve", "--host", "0.0.0.0"]

FROM offline AS neural
USER root
COPY requirements.txt ./
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.6.0 && \
    pip install --no-cache-dir -r requirements.txt
USER ops
ENV HF_HOME=/home/ops/.cache/huggingface
CMD ["python", "-m", "opsrag", "serve", "--host", "0.0.0.0"]
