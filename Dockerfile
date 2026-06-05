FROM python:3.11-slim

WORKDIR /app

# Install system deps for lxml / torch
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Install Python deps first (cached layer)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source code
COPY app.py .
COPY src/ src/
COPY eval/ eval/
COPY data/ data/

# Copy pre-built vector store — avoids 3-min embedding rebuild on first run
# Recipients get instant RAG queries without any setup
COPY vector_store/ vector_store/

# ANTHROPIC_API_KEY must be passed at runtime:
#   docker run -e ANTHROPIC_API_KEY=sk-ant-... -p 8501:8501 pharma-dashboard
# Never bake secrets into the image.
ENV ANTHROPIC_API_KEY=""
ENV WANDB_API_KEY=""

EXPOSE 8501

# Disable Streamlit's browser auto-open and usage stats in container
CMD ["streamlit", "run", "app.py", \
     "--server.port=8501", \
     "--server.address=0.0.0.0", \
     "--browser.gatherUsageStats=false", \
     "--server.headless=true"]
