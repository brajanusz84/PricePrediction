# Cloud Whale Hunter - Dockerfile (No Redis)
# Optimized for cloud deployment

FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    gcc \
    g++ \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first (for Docker layer caching)
COPY requirements_cloud.txt .

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements_cloud.txt

# Copy application code
COPY whale_hunter_cloud_optimized.py .

# Create non-root user for security
RUN useradd -m -u 1000 whalerunner && \
    chown -R whalerunner:whalerunner /app
USER whalerunner

# Environment variables for cloud deployment
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import requests; requests.get('https://api-testnet.bybit.com/v5/market/time', timeout=5)"

# Labels for cloud deployment
LABEL name="whale-hunter-cloud" \
      version="1.0" \
      description="Cloud-optimized whale hunter without Redis" \
      maintainer="whale-team"

# Expose port (if needed for health checks)
EXPOSE 8080

# Run the application
CMD ["python", "whale_hunter_cloud_optimized.py"]

# ===== BUILD AND RUN COMMANDS =====
#
# Build image:
# docker build -t whale-hunter-cloud .
#
# Run container:
# docker run --name whale-hunter -d whale-hunter-cloud
#
# Run with environment variables:
# docker run -e BYBIT_API_KEY=your_key -e BYBIT_API_SECRET=your_secret whale-hunter-cloud
#
# Run interactively:
# docker run -it whale-hunter-cloud
#
# View logs:
# docker logs whale-hunter
#
# ===== CLOUD DEPLOYMENT =====
#
# AWS ECS:
# - Use this Dockerfile with ECS task definition
# - Configure CPU/memory limits
# - Set environment variables via task definition
#
# Google Cloud Run:
# - Deploy directly from this Dockerfile  
# - Automatic scaling
# - Pay per use
#
# Azure Container Instances:
# - Deploy container with minimal configuration
# - Supports environment variables
#
# Heroku:
# - Add heroku.yml with this Dockerfile
# - Use worker dyno type
#
# ===== ENVIRONMENT VARIABLES =====
# BYBIT_API_KEY=your_api_key_here
# BYBIT_API_SECRET=your_api_secret_here  
# BYBIT_TESTNET=true
# MAX_MEMORY_MB=512
# ANALYSIS_INTERVAL=2.0
# LOG_LEVEL=INFO
#
# ===== RESOURCE REQUIREMENTS =====
# CPU: 0.5 vCPU minimum
# Memory: 512MB minimum
# Storage: 1GB minimum
# Network: Stable internet connection