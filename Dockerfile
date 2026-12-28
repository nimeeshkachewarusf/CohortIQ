FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.lock .
RUN --mount=type=secret,id=ca_bundle,target=/run/secrets/ca_bundle if [ -f /run/secrets/ca_bundle ]; then export PIP_CERT=/run/secrets/ca_bundle; fi && pip install --no-cache-dir -r requirements.lock && pip check
COPY --chown=10001:10001 *.py index.html ./
COPY --chown=10001:10001 web/ web/
WORKDIR /state
RUN chown 10001:10001 /state
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=5s --start-period=90s CMD ["python","-c","import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"]
ENTRYPOINT ["python","/app/run.py","--host","0.0.0.0"]
CMD ["--demo"]
