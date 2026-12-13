"""Unit tests for the pluggable ranking component (common/ranking).

Covers the provider Protocol conformance, the noop true-identity
contract, the fake provider's overlap signal, and the service's
degrade-to-first-stage (None) behaviour on empty input, misconfig, and a
provider that violates the length contract.
"""

from __future__ import annotations

import pytest

from common.ranking import RankCandidate, get_ranking
from common.ranking.protocols import RankProvider
from common.ranking.providers.fake import FakeRanker
from common.ranking.providers.noop import NoopRanker


def _cand(cid: str, content: str, similarity: float) -> RankCandidate:
    return RankCandidate(id=cid, content=content, similarity=similarity)


def test_providers_conform_to_protocol():
    assert isinstance(NoopRanker(), RankProvider)
    assert isinstance(FakeRanker(), RankProvider)


@pytest.mark.asyncio
async def test_noop_is_true_identity_regardless_of_similarity():
    # similarity is NOT descending in input order — a naive "return
    # similarity" noop would reorder these; the true-identity noop must not.
    cands = [_cand("a", "x", 0.2), _cand("b", "y", 0.9), _cand("c", "z", 0.5)]
    scores = await NoopRanker().rank("q", cands)
    # scores strictly decreasing by position → sort(reverse) keeps order
    assert scores == sorted(scores, reverse=True)
    assert len(scores) == 3


@pytest.mark.asyncio
async def test_fake_rewards_word_overlap():
    cands = [
        _cand("a", "totally unrelated text", 0.5),
        _cand("b", "alpha matches the query", 0.5),
    ]
    scores = await FakeRanker().rank("alpha", cands)
    assert scores[1] > scores[0]  # overlap with "alpha" scores higher


@pytest.mark.asyncio
async def test_get_ranking_empty_returns_none():
    assert await get_ranking("q", []) is None


@pytest.mark.asyncio
async def test_get_ranking_defaults_to_noop_identity():
    # No tenant_config, no RANK_PROVIDER env → noop → strictly descending.
    cands = [_cand("a", "x", 0.1), _cand("b", "y", 0.9)]
    scores = await get_ranking("q", cands)
    assert scores is not None
    assert scores[0] > scores[1]  # position 0 ranked first (identity)


@pytest.mark.asyncio
async def test_get_ranking_fake_via_rank_provider(monkeypatch):
    monkeypatch.setenv("RANK_PROVIDER", "fake")
    cands = [_cand("a", "nope", 0.5), _cand("b", "alpha", 0.5)]
    scores = await get_ranking("alpha", cands)
    assert scores is not None
    assert scores[1] > scores[0]


@pytest.mark.asyncio
async def test_get_ranking_unknown_provider_degrades_to_none(monkeypatch):
    monkeypatch.setenv("RANK_PROVIDER", "does-not-exist")
    cands = [_cand("a", "x", 0.5)]
    assert await get_ranking("q", cands) is None


@pytest.mark.asyncio
async def test_get_ranking_length_contract_violation_degrades(monkeypatch):
    class BadRanker:
        provider_name = "bad"
        model = "bad"

        async def rank(self, query, candidates):
            return [0.1]  # wrong length vs 2 candidates

    monkeypatch.setattr(
        "common.ranking._service.get_rank_provider", lambda name, tc=None: BadRanker()
    )
    cands = [_cand("a", "x", 0.5), _cand("b", "y", 0.5)]
    assert await get_ranking("q", cands) is None


@pytest.mark.asyncio
async def test_local_provider_missing_dependency_is_permanent(monkeypatch, caplog):
    """``RANK_PROVIDER=local`` without sentence-transformers is a config fault.

    The default image ships without torch, so this is the likely outcome of
    flipping the provider. It can never succeed on retry, so it must classify
    as permanent rather than burn the retry budget at warning level.
    """
    import sys

    from common.ranking.errors import PermanentRankError
    from common.ranking.providers.local import LocalCrossEncoderRanker

    # Force the optional import to fail even where the package is installed.
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)
    ranker = LocalCrossEncoderRanker()
    with pytest.raises(PermanentRankError, match="sentence-transformers is required"):
        await ranker.rank("q", [_cand("a", "x", 0.5)])

    # ...and the service degrades rather than raising, logging at ERROR once.
    monkeypatch.setattr(
        "common.ranking._service.get_rank_provider", lambda name, tc=None: ranker
    )
    monkeypatch.setattr("common.ranking._service._permanent_logged", set())
    with caplog.at_level("ERROR"):
        out = await get_ranking("q", [_cand("a", "x", 0.5)])
    assert out is None
    assert any("not retrying" in rec.getMessage() for rec in caplog.records)


@pytest.mark.asyncio
async def test_retry_budget_below_one_disables_reranking(monkeypatch, caplog):
    """RANK_RETRY_ATTEMPTS=0 turns reranking off instead of overriding it.

    A budget of 0 makes the loop empty, so the provider was never called and
    "failed after 0 attempt(s)" was logged at ERROR on every search. A
    non-positive budget is now a configuration choice: no attempt, no error,
    first-stage order kept.
    """

    class CountingRanker:
        provider_name = "counting"
        model = "counting"
        calls = 0

        async def rank(self, query, candidates):
            CountingRanker.calls += 1
            return [0.5 for _ in candidates]

    monkeypatch.setattr(
        "common.ranking._service.get_rank_provider",
        lambda name, tc=None: CountingRanker(),
    )
    monkeypatch.setattr("common.ranking._service.RANK_RETRY_ATTEMPTS", 0)

    with caplog.at_level("DEBUG"):
        scores = await get_ranking("q", [_cand("a", "x", 0.5)])

    assert CountingRanker.calls == 0
    assert scores is None
    assert not [rec for rec in caplog.records if rec.levelname in ("ERROR", "WARNING")]


@pytest.mark.asyncio
async def test_negative_retry_budget_disables_reranking(monkeypatch):
    """A negative budget is treated the same way: off, not clamped to one."""

    class CountingRanker:
        provider_name = "counting"
        model = "counting"
        calls = 0

        async def rank(self, query, candidates):
            CountingRanker.calls += 1
            return [0.5 for _ in candidates]

    monkeypatch.setattr(
        "common.ranking._service.get_rank_provider",
        lambda name, tc=None: CountingRanker(),
    )
    monkeypatch.setattr("common.ranking._service.RANK_RETRY_ATTEMPTS", -3)

    assert await get_ranking("q", [_cand("a", "x", 0.5)]) is None
    assert CountingRanker.calls == 0


def test_retry_budget_constant_keeps_an_explicit_zero(monkeypatch):
    import importlib

    import common.ranking.constants as constants

    monkeypatch.setenv("RANK_RETRY_ATTEMPTS", "0")
    try:
        assert importlib.reload(constants).RANK_RETRY_ATTEMPTS == 0
    finally:
        monkeypatch.undo()
        importlib.reload(constants)
