"""The Trajectory model: contract C1, version 1.

A trajectory is the ordered record of what an agent did during one run: every tool call and
model call, the final answer, why it stopped, and what it cost. Pydantic is used here because
this model *is* the published contract; the JSON Schema is generated from it (see ADR 0001).
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION: Literal["1"] = "1"

type StepType = Literal["tool_call", "llm_call"]
type StopReason = Literal["completed", "step_limit", "timeout", "error"]
type JsonValue = str | int | float | bool | list[Any] | dict[str, Any] | None


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Step(_Strict):
    """One action the agent took: a tool call or a model call."""

    index: int = Field(ge=0, description="Position of the step in the run, starting at 0.")
    type: StepType = Field(description="What kind of action this step was.")
    name: str = Field(
        min_length=1, description="Tool name for tool calls, model name for model calls."
    )
    arguments: dict[str, Any] = Field(
        default_factory=dict[str, Any], description="Arguments passed to the tool."
    )
    result: JsonValue = Field(default=None, description="What the tool returned.")
    error: str | None = Field(default=None, description="Error message if the step failed.")
    duration_ms: float = Field(default=0, ge=0, description="Wall time of the step.")

    @property
    def failed(self) -> bool:
        return self.error is not None


class Usage(_Strict):
    """Token and cost totals for the whole run."""

    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    cached_tokens: int = Field(default=0, ge=0)
    cost_usd: float = Field(default=0.0, ge=0)


class Trajectory(_Strict):
    """Everything an agent did in one run (contract C1, schema version 1)."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        title="Trajectory",
        json_schema_extra={
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "$id": "https://github.com/issamYahiaoui/agent-trajectory-evals/schema/trajectory.v1.schema.json",
        },
    )

    schema_version: Literal["1"] = Field(description='Contract version. Always "1".')
    run_id: str = Field(min_length=1)
    task_id: str = Field(min_length=1)
    harness: str = Field(description="The agent SDK or loop that produced the run.")
    model: str = Field(description="The main model used in the run.")
    steps: list[Step] = Field(default_factory=list[Step])
    final_answer: str | None = Field(
        default=None, description="The agent's answer; null if it never produced one."
    )
    stop_reason: StopReason
    usage: Usage = Field(default_factory=Usage)
    duration_ms: float = Field(default=0, ge=0)

    @model_validator(mode="after")
    def _steps_are_numbered_in_order(self) -> "Trajectory":
        for position, step in enumerate(self.steps):
            if step.index != position:
                raise ValueError(
                    f"steps[{position}] has index {step.index}; "
                    "steps must be numbered 0, 1, 2, ... in order"
                )
        return self

    @property
    def tool_calls(self) -> list[Step]:
        return [step for step in self.steps if step.type == "tool_call"]

    def calls_to(self, name: str) -> list[Step]:
        """Every tool call to the tool called `name`, in order."""
        return [step for step in self.tool_calls if step.name == name]
