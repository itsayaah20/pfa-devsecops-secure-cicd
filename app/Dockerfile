# À épingler par digest : python:3.13-alpine@sha256:...
FROM python:3.13-alpine@sha256:8451adc2cf05f2fb0c76ef80e3a9f9b6866b1d20137f6d39e9dc955c41cb7f56 AS build
WORKDIR /build
COPY requirements.txt .
RUN python -m venv /venv && /venv/bin/pip install --no-cache-dir -r requirements.txt \
 && /venv/bin/pip uninstall -y pip

FROM python:3.13-alpine@sha256:8451adc2cf05f2fb0c76ef80e3a9f9b6866b1d20137f6d39e9dc955c41cb7f56
# Écart volontaire par rapport au guide (section 15.1) : pip est inutile à l'exécution et embarque
# ses propres urllib3/msgpack/setuptools (CVE HIGH), on le retire donc de l'image finale.
RUN apk upgrade --no-cache && adduser -D -H -u 10001 app \
 && python -m pip uninstall -y pip && rm -rf /usr/local/lib/python3.13/ensurepip
COPY --from=build /venv /venv
WORKDIR /app
COPY main.py ./
COPY templates ./templates
COPY static ./static
ENV PATH=/venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001
EXPOSE 8000
HEALTHCHECK CMD ["wget", "-qO-", "http://127.0.0.1:8000/healthz"]
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]
