# Image Alpine mise à jour à la construction (apk upgrade) : corrige les CVE
# déjà corrigées en amont mais absentes de l'image de base.
# À épingler par digest : python:3.13-alpine@sha256:...
FROM python:3.13-alpine AS build
WORKDIR /build
COPY app/requirements.txt .
RUN python -m venv /venv && /venv/bin/pip install --no-cache-dir -r requirements.txt \
 && /venv/bin/pip uninstall -y pip

FROM python:3.13-alpine
# pip est inutile à l'exécution et embarque ses propres urllib3/msgpack/setuptools (CVE HIGH) :
# on le retire de l'image finale (écart volontaire par rapport au guide, section 15.1).
RUN apk upgrade --no-cache && adduser -D -H -u 10001 app \
 && python -m pip uninstall -y pip && rm -rf /usr/local/lib/python3.13/ensurepip
COPY --from=build /venv /venv
WORKDIR /app
COPY app/ .
ENV PATH=/venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001
EXPOSE 5000
HEALTHCHECK CMD ["wget", "-qO-", "http://127.0.0.1:5000/health"]
CMD ["python", "app.py"]
