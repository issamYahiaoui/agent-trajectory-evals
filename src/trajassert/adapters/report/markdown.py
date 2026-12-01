"""The pull-request comment: suite score change, then the tests that moved."""

from trajassert.domain.score import ScoreDiff, TestDelta

MARKER = "<!-- trail-score-diff -->"
_MAX_ROWS = 30


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value:.1%}"


def _signed(value: float) -> str:
    return f"{value * 100:+.1f} pts"


def _row(delta: TestDelta) -> str:
    if delta.base is None:
        trend = "🆕"
    elif delta.head is None:
        trend = "🗑️"
    else:
        trend = "🔺" if delta.change > 0 else "🔻" if delta.change < 0 else "="
    failed = "<br>".join(f"`{name}`" for name in delta.newly_failed[:5]) or ""
    return f"| {trend} `{delta.nodeid}` | {_pct(delta.base)} | {_pct(delta.head)} | {failed} |"


def render_markdown(diff: ScoreDiff) -> str:
    """One comment body, starting with a marker so the Action can update it in place."""
    head_passed, head_total = diff.head.counts
    verdict = (
        f"❌ Score dropped by more than the allowed {diff.threshold:.1%}."
        if diff.failed
        else "✅ Within the allowed drop."
        if diff.threshold > 0
        else "✅ No drop."
    )
    summary = (
        f"base {diff.base.score:.1%}: **{_signed(diff.change)}**. {verdict}"
        if diff.has_base
        else "no base score to compare with yet."
    )
    lines = [
        MARKER,
        "### 👣 Trail score",
        "",
        f"**{diff.head.score:.1%}** ({head_passed}/{head_total} checks), {summary}",
        "",
    ]
    if diff.changed:
        lines += [
            "| Test | Base | Head | Newly failing checks |",
            "|---|---|---|---|",
            *(_row(delta) for delta in diff.changed[:_MAX_ROWS]),
        ]
        if len(diff.changed) > _MAX_ROWS:
            lines.append(f"\n…and {len(diff.changed) - _MAX_ROWS} more.")
    else:
        lines.append("No test changed score.")
    base_commit = (diff.base.commit or "unknown")[:12]
    head_commit = (diff.head.commit or "unknown")[:12]
    lines += ["", f"<sub>base `{base_commit}` → head `{head_commit}`</sub>"]
    return "\n".join(lines) + "\n"
