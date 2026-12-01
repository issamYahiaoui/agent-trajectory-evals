"""A deterministic judge for tests and CI without API keys."""

from collections.abc import Callable, Mapping, Sequence

from trajassert.domain.facts import Fact, Question
from trajassert.domain.trajectory import Trajectory

type Rule = bool | Fact | Callable[[Trajectory], bool | Fact]


class FakeJudge:
    """Answers each question from a fixed rule keyed by the question's key.

    A rule is a fixed answer (`True`), a full `Fact`, or a function of the trajectory.
    Unknown keys raise `KeyError`, so a test cannot silently pass on a typo.
    """

    def __init__(self, rules: Mapping[str, Rule]) -> None:
        self._rules = dict(rules)
        self.asked: list[Question] = []

    def extract(self, trajectory: Trajectory, questions: Sequence[Question]) -> list[Fact]:
        facts: list[Fact] = []
        for question in questions:
            self.asked.append(question)
            if question.key not in self._rules:
                raise KeyError(f"FakeJudge has no rule for {question.key!r}")
            rule = self._rules[question.key]
            answer = rule(trajectory) if callable(rule) else rule
            facts.append(answer if isinstance(answer, Fact) else Fact(question.key, answer))
        return facts
