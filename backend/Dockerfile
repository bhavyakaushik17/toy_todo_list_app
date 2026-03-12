# Toy App backend — Cloud Run (port 8080)
FROM python:3.13-slim

WORKDIR /app

# Install dependencies from pyproject.toml
COPY pyproject.toml ./
COPY . .
RUN pip install --no-cache-dir .

# Cloud Run expects port 8080
EXPOSE 8080

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080"]
