FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libreoffice-writer libreoffice-calc libreoffice-impress python3-uno fonts-noto-cjk poppler-utils && rm -rf /var/lib/apt/lists/*
COPY requirements.production.lock ./
ARG PIP_INDEX_URL=https://pypi.org/simple
RUN pip install --no-cache-dir -r requirements.production.lock && useradd --uid 10001 --create-home agent && mkdir data && chown agent:agent data
COPY app ./app
USER agent
EXPOSE 8080
CMD ["uvicorn", "app.api:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]
