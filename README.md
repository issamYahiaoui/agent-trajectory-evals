# 👣 Trail

pytest assertions for what an agent did, not just what it said, with the score change posted on every pull request.

> [!NOTE]
> Under construction. See `SPEC.md` for what is being built and `ROADMAP.md` for progress.

## Usage

```python
from trajassert import Trajectory, expect

run = Trajectory.model_validate_json(open("examples/support_refund.trajectory.json").read())

(
    expect(run)
    .called("lookup_order")
    .never_called("delete_account")
    .called_before("check_refund_policy", "issue_refund")
    .tool_args("issue_refund", where={"order_id": "A-1042"})
    .max_steps(10)
    .final_answer(contains="refund")
    .cost_under(0.05)
)
```

A failed assertion raises `TrajectoryAssertionError` (an `AssertionError`), and the message
names the step that broke it:

```text
never_called('issue_refund') failed for run 'run-0001' (task 'support-refund', harness 'example')
  expected 'issue_refund' never to be called, but it was called at step 3
  steps:
    [  0] model example-model
    [  1] lookup_order(order_id='A-1042')
    [  2] check_refund_policy(order_id='A-1042', reason='damaged')
  > [  3] issue_refund(order_id='A-1042', amount=59.0)
    [  4] model example-model
```

The trajectory format (contract C1) is published as JSON Schema in
[`schema/trajectory.v1.schema.json`](schema/trajectory.v1.schema.json).

## Development

```sh
make dev                       # uv sync
make lint typecheck test       # ruff, pyright strict, pytest with coverage
make schema                    # regenerate the JSON Schema after changing the model
```

<!-- SERIES:START -->
## Part of a series

Small, measured pieces of the agent stack. Each works alone and plugs into the next.

| | Repo | What it is |
|---|---|---|
| 📼 Tape | [`llm-replay-proxy`](https://github.com/issamYahiaoui/llm-replay-proxy) | Record real LLM API traffic once, replay it byte for byte in tests, in any language. |
| 🧰 Once | [`tool-once`](https://github.com/issamYahiaoui/tool-once) | Define an agent tool once in TypeScript; use it in every SDK and over MCP. |
| 🤺 Shootout | [`agent-harness-shootout`](https://github.com/issamYahiaoui/agent-harness-shootout) | The same ten agent tasks run through five harnesses, with trajectories, tokens, latency and success side by side. |
| **👣 Trail** | [`agent-trajectory-evals`](https://github.com/issamYahiaoui/agent-trajectory-evals) | pytest assertions for what an agent did, not just what it said, with the score change posted on every pull request. |
| 📒 Ledger | [`agent-memory-ledger`](https://github.com/issamYahiaoui/agent-memory-ledger) | A memory service for agents where every write records why it happened and every recall shows its score. |
| 🎧 Callsift | [`callsift`](https://github.com/issamYahiaoui/callsift) | Classify call recordings into a strict QA schema using several engines fused by deterministic rules, with reproducible evals. |
| 🚧 Gatekeeper | [`rag-pr-gate`](https://github.com/issamYahiaoui/rag-pr-gate) | A RAG service where no retrieval change merges without its effect on recall and citation correctness showing up on the pull request. |
| ✍️ Countersign | [`agent-tool-confirm`](https://github.com/issamYahiaoui/agent-tool-confirm) | Human approval for destructive agent tool calls, as a small library: the model cannot change the arguments between preview and execution. |
| ⏱️ Stopwatch | [`voice-latency-bench`](https://github.com/issamYahiaoui/voice-latency-bench) | How much latency does your voice agent framework add, and how do Arabic and English compare? |
| 📞 Caller | [`voice-agent-evals`](https://github.com/issamYahiaoui/voice-agent-evals) | Regression tests for voice agents with pre-recorded callers, so the same call is placed the same way every time. |
| 🔦 Beacon | [`agent-observability-grafana`](https://github.com/issamYahiaoui/agent-observability-grafana) | One Grafana stack for agents built on any SDK: collector rules that normalise each SDK's telemetry to the OpenTelemetry GenAI conventions, and dashboards built only on those names. |
| ✂️ Tailor | [`llm-context-fit`](https://github.com/issamYahiaoui/llm-context-fit) | Fit a conversation into a token budget without breaking it: tool results are cut by whole records, stay valid JSON, and say how much was removed. |
| 🧹 Thrift | [`prompt-cache-lint`](https://github.com/issamYahiaoui/prompt-cache-lint) | Find what breaks your prompt cache, offline, in CI, and put a price on it. |
| ⚖️ Verdict | [`llm-decide`](https://github.com/issamYahiaoui/llm-decide) | Ask a model a typed question and get probabilities, not prose. |
| 🚪 Open Door | [`ai-crawl-readiness`](https://github.com/issamYahiaoui/ai-crawl-readiness) | Can AI crawlers and answer engines actually read your site? One binary, one score, with evidence. |
| 🧱 Stack | [`agent-stack`](https://github.com/issamYahiaoui/agent-stack) | The whole series running together from one compose file. |
<!-- SERIES:END -->
