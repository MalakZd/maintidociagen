FROM python:3.13-slim AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
RUN useradd --create-home --uid 1000 maintidoc && install -d -o maintidoc /data

# Bot : aucune donnée documentaire ni bibliothèque de modèles dans l'image.
FROM base AS bot
COPY requirements-bot.txt .
RUN pip install -r requirements-bot.txt
COPY src/__init__.py src/config.py src/
COPY src/bot src/bot
USER maintidoc
CMD ["python", "-m", "src.bot.telegram_bot"]

# API et interface Web.
FROM base AS app
COPY requirements.txt requirements-bot.txt ./
RUN pip install --extra-index-url https://download.pytorch.org/whl/cpu "torch==$(sed -n 's/^torch==//p' requirements.txt)+cpu" -r requirements.txt
COPY config config
COPY prompts prompts
COPY src src
COPY data/pdfs data/pdfs
COPY data/extracted data/extracted
USER maintidoc
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "src.api.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
