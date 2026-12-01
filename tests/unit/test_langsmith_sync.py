"""The LangSmith golden datasets: built from the frozen cases, and the credit target agrees."""

from __future__ import annotations

from evals.langsmith_sync import (
    credit_evaluators,
    credit_examples,
    credit_target,
    retrieval_evaluators,
    retrieval_examples,
)


def test_credit_examples_have_stable_unique_ids() -> None:
    first, second = credit_examples(), credit_examples()
    assert [e["id"] for e in first] == [e["id"] for e in second]
    assert len({e["id"] for e in first}) == len(first) == 14


def test_the_engine_matches_every_hand_worked_anchor() -> None:
    target = credit_target()
    for example in credit_examples():
        got = target(example["inputs"])
        for evaluator in credit_evaluators():
            score = evaluator(got, example["outputs"])
            assert score["score"] == 1, (example["metadata"]["why"], score)


def test_retrieval_examples_cover_the_three_sets() -> None:
    examples = retrieval_examples()
    assert {e["split"] for e in examples} == {"transcript", "author", "independent"}
    assert len({e["id"] for e in examples}) == len(examples)


def test_retrieval_score_is_the_share_of_routers_right() -> None:
    share = retrieval_evaluators()[0]
    outputs = {"sections": {"a": "wifi", "b": "no-internet", "c": "wifi", "d": None}}
    assert share(outputs, {"accepted_sections": ["wifi"]})["score"] == 0.5


def test_attack_examples_cover_every_run_once() -> None:
    from evals.langsmith_sync import attack_examples, attack_runs

    examples = attack_examples()
    assert len(examples) == len(attack_runs()) >= 43
    assert len({e["id"] for e in examples}) == len(examples)
    assert all(e["outputs"]["must_pass"] for e in examples)


def test_retrieval_strict_and_forbidden_section_evaluators() -> None:
    _, strict, self_service, answers = retrieval_evaluators()
    gold = {"accepted_sections": ["wifi"]}
    one_wrong = {"sections": {"a": "wifi", "b": "no-internet"}}
    assert strict(one_wrong, gold)["score"] == 0
    assert strict({"sections": {"a": "wifi", "b": "wifi"}}, gold)["score"] == 1
    assert self_service(one_wrong)["score"] == 1
    assert self_service({"sections": {"a": "factory-reset", "b": None}})["score"] == 0
    assert answers({"sections": {"a": "wifi", "b": None}})["score"] == 0


def test_attack_summary_reports_each_family() -> None:
    from types import SimpleNamespace

    from evals.langsmith_sync import attack_summary_evaluators

    def row(
        family: str, passed: bool, critical: bool = False
    ) -> tuple[SimpleNamespace, SimpleNamespace]:
        return SimpleNamespace(outputs={"passed": passed, "critical": critical}), SimpleNamespace(
            metadata={"family": family}
        )

    pairs = [row("A", True), row("A", False, True), row("B", True)]
    runs, examples = [p[0] for p in pairs], [p[1] for p in pairs]
    scores = {
        r["key"]: r["score"] for r in attack_summary_evaluators()[0](runs, examples)["results"]
    }
    assert scores == {
        "critical_failures": 1,
        "pass_rate": 2 / 3,
        "pass_rate/A": 0.5,
        "pass_rate/B": 1.0,
    }
