FROM python:3.12-slim

# No .pyc files in the image, and log lines appear immediately instead of being buffered.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /code

# Copy requirements first: Docker reuses this slow step when only the code changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Only the app code goes in the image (no tests, no .env, no dev tools).
COPY app/ app/

# A normal user with no shell login and no home folder, so the API does not run as root.
RUN useradd --system --no-create-home appuser
USER appuser

EXPOSE 8000
# 0.0.0.0 is needed so the port is reachable from outside the container.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
