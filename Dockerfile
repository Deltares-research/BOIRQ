# STEP 1: Use an official Python runtime as a parent image
FROM python:3.13-slim

RUN apt-get update && apt-get install -y --no-install-recommends git curl && rm -rf /var/lib/apt/lists/*
# Set the working directory in the container
WORKDIR /app

# Prevent Python from writing pyc files to disc
ENV PYTHONDONTWRITEBYTECODE=1
# Ensure Python output is sent straight to the terminal without buffering
ENV PYTHONUNBUFFERED=1

# Create a virtual environment
ENV VIRTUAL_ENV=/app/venv
RUN python3 -m venv $VIRTUAL_ENV
ENV PATH="$VIRTUAL_ENV/bin:$PATH"
ENV BOIRQ_MCP_TRANSPORT=streamable-http
ENV BOIRQ_MCP_HOST=0.0.0.0
ENV BOIRQ_MCP_PORT=8000

# Copy project files
COPY ./data/ ./data/
COPY ./requirements-runtime.txt ./requirements-runtime.txt
COPY ./src/ ./src/
COPY ./skills/ ./skills/

# Install dependencies into the virtual environment
RUN pip install --upgrade pip && pip install --no-cache-dir -r requirements-runtime.txt

# Expose the port that Streamlit runs on
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 CMD curl --fail http://localhost:8000/mcp/_stcore/health

ENTRYPOINT ["streamlit", "run", "src/agent/app.py", "--server.port=8000", "--server.address=0.0.0.0", "--server.baseUrlPath=mcp"]
