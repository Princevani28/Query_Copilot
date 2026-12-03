FROM python:3.11-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 HF_HOME=/models
WORKDIR /srv
COPY requirements.txt .
ARG INSTALL_ML=false
COPY requirements-ml.txt .
RUN pip install -r requirements.txt && if [ "$INSTALL_ML" = "true" ]; then pip install -r requirements-ml.txt; fi
COPY app ./app
RUN useradd -r -u 10001 qc && mkdir -p /models && chown -R qc /models /srv
USER qc
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=12 --start-period=20s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/ready', timeout=2).status==200 else 1)"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
