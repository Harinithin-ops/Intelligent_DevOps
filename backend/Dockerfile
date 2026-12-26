FROM alpine:3.23

# Use Alpine's native scientific stack because scikit-learn lacks musllinux wheels.
RUN apk upgrade --no-cache \
    && apk add --no-cache python3 py3-scikit-learn py3-numpy ca-certificates \
    && python3 -m venv --system-site-packages --without-pip /opt/venv \
    && adduser -D -u 10001 intellideploy
ENV PATH="/opt/venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1

WORKDIR /app
COPY requirements.txt ./requirements.txt
RUN apk add --no-cache --virtual .installer py3-pip \
    && /usr/bin/python3 -m pip --python /opt/venv install --no-cache-dir --only-binary=:all: -r requirements.txt \
    && apk del .installer \
    && python -c "import asyncpg, psycopg, uvicorn; from sklearn.ensemble import IsolationForest"
COPY alembic.ini ./alembic.ini
COPY alembic ./alembic
COPY app ./app

USER intellideploy
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--no-proxy-headers", "--host", "0.0.0.0", "--port", "8000"]
