FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --upgrade pip && pip install .

# Usuário sem privilégios
RUN useradd --create-home --uid 1000 app
USER app

EXPOSE 8000

# A chave vem do ambiente em tempo de execução: docker run --env-file .env ...
CMD ["uvicorn", "extrator.api:app", "--host", "0.0.0.0", "--port", "8000"]
