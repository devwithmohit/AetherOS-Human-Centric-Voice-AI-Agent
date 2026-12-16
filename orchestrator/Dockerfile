FROM python:3.11-slim

WORKDIR /app

# Install build dependencies for llama-cpp-python (if building from source)
RUN apt-get update && apt-get install -y \
    curl \
    build-essential \
    cmake \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY app/ ./app/
COPY llm_engine.py ./
COPY smart_navigation.py ./
COPY prompts/ ./prompts/

# Create models directory (mount point for LLM models)
RUN mkdir -p /models

EXPOSE 8001

HEALTHCHECK --interval=10s --timeout=5s --start-period=10s --retries=5 \
  CMD curl -f http://localhost:8001/health || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]
