FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /runner
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY runner_api.py sandbox_exec.py ./
USER root
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8080/health', timeout=2).status==200 else 1)"
CMD ["uvicorn", "runner_api:app", "--host", "0.0.0.0", "--port", "8080"]
