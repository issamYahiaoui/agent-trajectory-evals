"""Emit check results as `gen_ai.evaluation.result` events (contract C5).

Off unless asked for (`pytest --trail-otel`). Needs the `otel` extra:
`pip install 'trajassert[otel]'`. Events go to the OTLP endpoint in the standard
`OTEL_EXPORTER_OTLP_*` variables. Check messages can quote tool arguments and the final answer,
so they are sent as `gen_ai.evaluation.explanation` only with `--trail-otel-content`, and
are masked first when `--trail-redact` is set.
"""

from typing import TYPE_CHECKING

from trajassert.domain.score import ScoreFile

if TYPE_CHECKING:
    from opentelemetry._logs import Logger
    from opentelemetry.sdk._logs import LoggerProvider as SDKLoggerProvider

EVENT_NAME = "gen_ai.evaluation.result"
SEMCONV_VERSION = "0.1.0"


def emit_evaluations(logger: "Logger", score: ScoreFile, *, include_content: bool = False) -> int:
    """One event per check, and one for the suite score. Returns how many were emitted."""
    common: dict[str, str] = {"vcs.ref.head.revision": score.commit or "unknown"}
    emitted = 0
    for test in score.tests:
        for run in test.runs:
            for check in run.checks:
                attributes: dict[str, str | float | int] = {
                    **common,
                    "gen_ai.evaluation.name": check.name,
                    "gen_ai.evaluation.score.value": 1.0 if check.passed else 0.0,
                    "gen_ai.evaluation.score.label": "pass" if check.passed else "fail",
                    "gen_ai.request.model": run.model,
                    "trail.test": test.nodeid,
                    "trail.run_id": run.run_id,
                    "trail.task_id": run.task_id,
                    "trail.harness": run.harness,
                }
                if check.offending_step is not None:
                    attributes["trail.offending_step"] = check.offending_step
                if include_content:
                    attributes["gen_ai.evaluation.explanation"] = check.message
                logger.emit(event_name=EVENT_NAME, attributes=attributes)
                emitted += 1
    passed, total = score.counts
    logger.emit(
        event_name=EVENT_NAME,
        attributes={
            **common,
            "gen_ai.evaluation.name": "trail.suite",
            "gen_ai.evaluation.score.value": score.score,
            "gen_ai.evaluation.score.label": f"{passed}/{total}",
        },
    )
    return emitted + 1


def otlp_logger_provider() -> "SDKLoggerProvider":
    """An SDK logger provider exporting over OTLP/HTTP, configured from the environment."""
    try:
        from opentelemetry.exporter.otlp.proto.http._log_exporter import (  # noqa: PLC0415
            OTLPLogExporter,
        )
        from opentelemetry.sdk._logs import LoggerProvider  # noqa: PLC0415
        from opentelemetry.sdk._logs.export import BatchLogRecordProcessor  # noqa: PLC0415
        from opentelemetry.sdk.resources import Resource  # noqa: PLC0415
    except ImportError as error:  # pragma: no cover - depends on the optional extra
        raise RuntimeError("--trail-otel needs: pip install 'trajassert[otel]'") from error
    provider = LoggerProvider(resource=Resource.create({"service.name": "trail"}))
    provider.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter()))
    return provider
