# Runs the sample agent's trajectory tests and writes the score file and HTML report to /out.
# The library itself is installed with pip/uv; this image is the one-command demo and the
# image whose size the "By the numbers" table reports.
FROM python:3.12-slim AS build
RUN pip install --no-cache-dir uv==0.11.32
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --locked --no-dev --no-install-project --no-editable --extra otel
COPY src ./src
RUN uv sync --locked --no-dev --no-editable --extra otel

FROM python:3.12-slim
ENV PATH="/opt/venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1
COPY --from=build /opt/venv /opt/venv
WORKDIR /app
COPY examples ./examples
RUN useradd --create-home trail && mkdir /out && chown trail /out
USER trail
ENTRYPOINT ["python", "-m", "pytest", "examples/sample_agent", "-p", "no:cacheprovider", \
    "--trail-score=/out/score.json", "--trail-html=/out/report.html"]
