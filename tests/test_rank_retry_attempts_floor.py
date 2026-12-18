"""RANK_RETRY_ATTEMPTS is a count of attempts, so it can never be below 1.

Before the floor, ``RANK_RETRY_ATTEMPTS=0`` left the loop in
``_service.get_ranking`` empty: the provider was never called, a failure was
recorded, and every search logged "Ranking failed after 0 attempt(s)" (#2263).
"""

from __future__ import annotations

import importlib

import pytest

from common.ranking import _service, constants
from common.ranking.constants import retry_attempts
from common.ranking.protocols import RankCandidate
from common.ranking.providers.fake import FakeRanker


@pytest.mark.parametrize("raw", ["0", "-1", "-30"])
def test_a_budget_below_one_becomes_one(raw: str) -> None:
    assert retry_attempts(raw) == 1


@pytest.mark.parametrize(("raw", "expected"), [("1", 1), ("3", 3), (" 2 ", 2)])
def test_a_real_budget_is_kept(raw: str, expected: int) -> None:
    assert retry_attempts(raw) == expected


def test_an_unset_budget_is_the_documented_default() -> None:
    assert retry_attempts(None) == 1


def test_the_env_value_reaches_the_constant_with_the_floor(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RANK_RETRY_ATTEMPTS", "0")
    try:
        assert importlib.reload(constants).RANK_RETRY_ATTEMPTS == 1
    finally:
        monkeypatch.undo()
        importlib.reload(constants)


class _CountingRanker:
    """The fake provider, counting how many times the service actually calls it."""

    def __init__(self) -> None:
        self.calls = 0
        self._inner = FakeRanker()

    @property
    def provider_name(self) -> str:
        return "fake"

    @property
    def model(self) -> str:
        return "fake"

    async def rank(self, query: str, candidates: list[RankCandidate]) -> list[float]:
        self.calls += 1
        return await self._inner.rank(query, candidates)


@pytest.mark.asyncio
async def test_a_zero_budget_still_calls_the_provider_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """The loop bound is what the parser produces, so a zero budget is one call, not none."""
    provider = _CountingRanker()
    monkeypatch.setattr(_service, "_resolve_provider_or_degrade", lambda: provider)
    monkeypatch.setattr(_service, "RANK_RETRY_ATTEMPTS", retry_attempts("0"))
    candidates = [
        RankCandidate(id="a", content="alpha", similarity=0.9),
        RankCandidate(id="b", content="beta", similarity=0.1),
    ]
    scores = await _service.get_ranking("alpha", candidates)

    assert provider.calls == 1, "the provider ran, rather than the loop being empty"
    assert scores is not None and len(scores) == len(candidates)
