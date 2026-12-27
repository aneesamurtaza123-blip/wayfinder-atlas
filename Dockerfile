# Wayfinder Atlas - online version (Hugging Face Spaces or any Docker host)
FROM mcr.microsoft.com/playwright/python:v1.49.0-jammy

RUN apt-get update && apt-get install -y --no-install-recommends libcairo2 fontconfig fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt "playwright==1.49.0" cairosvg

COPY . .
RUN python build_assets.py && mkdir -p /app/results && chmod -R 777 /app/results

ENV PUBLIC_MODE=1 PORT=10000 MAX_SITES=10 PYTHONUNBUFFERED=1
EXPOSE 10000
CMD ["python", "app.py"]
