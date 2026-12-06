FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg \
 && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY api/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY api/app /app/app
COPY contracts /app/contracts
# round4/F: skill manifests + benchmarks read by app.skills (registry).
COPY skills /app/skills
COPY shared/llm.py /app/llm_shared.py
COPY shared/key_crypto.py /app/key_crypto.py
COPY shared/platforms.py /app/platforms.py
COPY shared/editorial.py /app/editorial.py
COPY shared/platform_rules_seed.py /app/platform_rules_seed.py
COPY worker/clip/templates.json /app/app/clip_templates.json
COPY worker/clip/fonts/NotoNaskhArabic-Regular.ttf /app/app/NotoNaskhArabic-Regular.ttf

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
