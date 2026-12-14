FROM python:3.11-slim AS runtime
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN --mount=type=bind,source=requirements.txt,target=/tmp/requirements.txt \
    pip install --no-cache-dir -r /tmp/requirements.txt

FROM runtime AS compiler
COPY app/ app/
COPY generate_eao_svg.py compile_release.py ./
RUN python compile_release.py

FROM runtime
COPY --from=compiler /release/ /app/
COPY config/ config/
COPY static/ app/static/
COPY eao_snapshot.svg ./
