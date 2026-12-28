# À épingler par digest : python:3.13-alpine@sha256:...
FROM python:3.13-alpine@sha256:2dafa4c95926379dcc636436837cce19e084c7c42cf65f141e011529febca06e AS build
WORKDIR /build
COPY requirements.txt .
RUN python -m venv /venv && /venv/bin/pip install --no-cache-dir -r requirements.txt \
 && /venv/bin/pip uninstall -y pip

FROM python:3.13-alpine@sha256:2dafa4c95926379dcc636436837cce19e084c7c42cf65f141e011529febca06e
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
