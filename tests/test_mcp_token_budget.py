"""Lock the tools/list token count so it can't silently regress.

Asserts ``tools/list`` encodes to ≤ ``CEILING_TOKENS`` cl100k tokens.

Skipped if ``tiktoken`` isn't installed (the package is available in this
repo's venv; a dev running the suite without it just skips this gate).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit


tiktoken = pytest.importorskip("tiktoken")

FIXTURES = Path(__file__).parent / "fixtures"

# Measured count after adding caura_keystones / caura_keystones_set
# (12 tools, CAURA-000): 4906 cl100k. Was 4796 with the 12 tools before
# Phase B's skills migration trimmed it to 10.
#
# 2026-05-14 (FRICTION-REPORT-V3 D5/D6): 5061 cl100k after expanding the
# keystones descriptions to (a) clarify ``agent_id`` is the TARGET agent
# for ``scope=agent`` and must NOT be passed for tenant/fleet scope, and
# (b) call out the ``rules`` (not ``keystones``) response-key shape. The
# external dev who wrote the v3 friction report lost ~10 minutes total
# to those two misreads; the +155 tokens per session are worth more than
# that across the install base.
#
# 2026-08-25 (C31 / wire-contract D2, ratified): 5296 cl100k after
# ``caura_recall`` gained the formerly REST-only knobs — ``valid_at``,
# ``min_similarity``, ``diagnostic`` — closing the MCP/REST parity gap
# MemoryImpact flagged as "C1+C2 together are a trap". Descriptions are
# already terse; the +96 is structural schema cost (three params × name/
# type/default/title). Ceiling 5200 → 5350 keeps ~50 tokens of headroom
# so the next accidental description bloat still trips this guard.
#
# 2026-08-26: 5321 cl100k (+25) after ``caura_keystones_set`` spelled out
# that the self-author tier needs an EXPLICIT agent_id, and that
# overwriting an existing doc_id also costs whatever its stored shape
# requires. A wet test read the old text as promising trust 1 for any
# "self" rule and filed the resulting 403 as a bug. Ceiling deliberately
# NOT raised — but note this spends half the margin above, leaving ~29.
# Trim before adding, or move the ceiling with a reason of your own.
#
# 2026-09-08: 5341 cl100k (+8) after ``caura_manage`` declared ``bulk_delete``
# and ``lineage`` — ops its handler already accepted and plugin/tools.json
# omitted — and disclosed that both are MCP-only, which is a real distinction
# for plugin callers because that dispatcher implements only the other four.
# Ceiling again NOT raised: the op ROLL-CALL came out of the description to pay
# for it. The ``op`` parameter enumerates all six in the same inputSchema, so
# the list was being bought twice; the surface split is the part no schema
# carries. Note also that the entry above recorded ~29 tokens of margin from
# 5321, and the fixture measured 5333 before this change — something in between
# spent 12 without writing itself down. Measure the fixture, do not trust the
# running total in this list.
#
# 2026-09-08 (carrying out the trim the entry above proposed): 5269 cl100k
# (-72) after removing five verbatim roll-calls — ``op`` from caura_doc and
# caura_keystones_set, ``focus`` from caura_insights, ``outcome_type`` from
# caura_evolve, and ``scope ∈ {...}; weight ∈ {...}`` from caura_keystones_set.
# Each is reproduced word for word by that parameter's own description in the
# same payload, so the list was being bought twice.
#
# CORRECTION to the prediction above, which said 48 (5341 -> 5293). 5293 is
# exactly what FOUR removals give: the note counted specs, and
# caura_keystones_set had two roll-calls, so it missed the 24-token
# scope+weight fragment. Both figures are honest measurements of different
# edits. If you budget from this ledger, count the edits, not the files.
# (Per-tool figures are still not quoted: dropping text moves tokenization
# boundaries, so the parts do not sum to the whole.)
#
# NOT trimmed, deliberately. The ``scope:`` clauses in caura_insights and
# caura_evolve look like roll-calls but carry trust thresholds and the
# "divergence requires fleet/all" / "fleet_id required" constraints, which no
# parameter description holds. And caura_keystones_set's TARGET-agent
# explanation, INVALID_ARGUMENTS consequence and trust-gating paragraph are
# what the 2026-05-14 and 2026-08-26 entries above bought, each after a real
# reader misread the shorter text. A parameter description repeats some of
# that wording — there, the duplication IS the fix, and removing it here
# would quietly reverse those two decisions.
#
# Ceiling 5350 -> 5320. The 2026-08-25 entry chose 5350 to keep ~50 tokens of
# headroom "so the next accidental description bloat still trips this guard";
# at 5269 that headroom is 81 and the guard is looser than it was designed to
# be. Lowering it banks the saving instead of spending it on slack, and the
# next addition still only has to state its reason, as that entry asked.
#
# 2026-09-09 (D16): 5287 cl100k (+18) after ``caura_recall.top_k`` disclosed
# that superseded hits pull their newest correction in BEYOND the cap, marked
# ``injected:true``. The old text promised a maximum ("Max results") that
# successor injection has violated since A34 — a caller reading it could not
# explain a 10-item answer to a top_k=5 call. Ceiling NOT raised; 33 remain.
#
# 2026-09-22, first: the ledger above ends at 5287 and the fixture measured
# 5317 before this change, so 30 tokens were spent across three PRs that each
# skipped an entry. Measured from their fixtures: #682 (MCP SDK v2) +12, #1471
# (freshness_reference) +13, #1572 (route parameters) +5. Recorded rather than
# absorbed, because the 2026-09-08 entry already warned that the running total
# had drifted once and asked the next reader to measure the fixture instead —
# which is the only reason this was noticed. The headroom the D16 entry called
# 33 was in fact 3.
#
# 2026-09-22 (ax-0917-m-15): 5368 cl100k (+51) after ``caura_doc`` disclosed
# that a write also mints a memory carrying the doc's data and a delete
# un-mints it. Not bloat and not optional: ``mcp_register`` publishes
# ``spec.description`` and nothing else, so an MCP caller reads this string or
# reads nothing, and the string it read before pointed the other way ("For
# memories use caura_write"). An agent probe wrote a document and then met its
# own document's content in ``caura_recall`` output it never asked to populate.
# The clause also states what the op description cannot fit: the mint does NOT
# depend on ``data['summary']`` — that field gates doc *indexing* — so a caller
# cannot opt out by omitting it. Ceiling 5320 -> 5390, leaving 22.
#
# 2026-10-06 (M-19): ``caura_recall.top_k`` became optional (``anyOf``
# integer|null, default null), so an omitted top_k is left to the agent profile
# or the tenant default, as on REST, and a named one beats them. The description
# is unchanged. About +11 counted by hand; not measured, because tiktoken was
# not available where this was written, so the next entry should measure the
# fixture rather than trust this one. Ceiling NOT raised.
#
# 2026-10-07 (L-104, L-107, L-111, L-10, L-110, L-137): 5485 cl100k, measured
# by CI on caura-ai/caura#1994. Three tools gained a parameter their REST twins
# already take, and an MCP caller cannot pass one the schema does not list:
# ``caura_tune.reset``, ``caura_doc.force`` and
# ``caura_keystones_set.caller_agent_id``. The rest is descriptions that now
# say what the handler does: caura_doc's query bounds, caura_keystones'
# home-fleet default, and caura_manage no longer calling bulk_delete MCP-only.
# The +117 over 5368 includes the M-19 change above, which was never measured,
# so the split between the two is not known. Ceiling 5390 -> 5510, leaving 25.
#
# 2026-10-11 (L-119): ``caura_tune.reset_knobs`` clears the named knobs and keeps
# the rest, as REST ``PATCH /agents/{id}/tune?reset_knobs=`` now does. Neither
# surface could undo one knob's tuning without discarding the others. About +55
# counted by hand, not measured (tiktoken was not available where this was
# written), so the next entry should measure the fixture. Ceiling 5510 -> 5570.
#
# 2026-10-11 (L-30): ``caura_evolve.idempotency_key``, so a retried report
# replays the first answer instead of adjusting the weights again, as REST
# ``POST /evolve/report`` now does with ``Idempotency-Key``. An MCP caller
# cannot pass a key the schema does not list. About +47 counted by hand on top
# of L-119's unmeasured +55; tiktoken was again not available, so the next
# entry should measure the fixture. Ceiling 5570 -> 5620.
#
# 2026-11-04 (evidence contract v1, EC-08): 5691 cl100k, measured with tiktoken
# from the fixture; main measured 5592 before it, so the earlier hand counts
# overshot by 28. ``caura_write`` gained ``observed_at``, ``trace_id`` and
# ``tool_call_id``, which REST ``POST /memories`` takes in the same change: an
# MCP caller cannot record which tool call a memory came from unless the schema
# lists it. +99, nearly all of it the ``anyOf`` string|null boilerplate each
# optional parameter costs; the descriptions are three to five words. Ceiling
# 5620 -> 5720, leaving 29.
#
# 2026-11-04 (evidence contract v1, EC-14): 5743 cl100k (+23 over main's 5720,
# where EC-10/11/12 left it at the ceiling), measured with tiktoken from the
# fixture. ``caura_manage`` gained ``verify`` and ``unverify`` as ops rather
# than a new tool: two words in the ``op`` roll-call, one clause naming the
# trust bar, and the plugin-gap clause naming them, since the plugin dispatches
# neither. Ceiling 5720 -> 5743, raised by exactly the delta, leaving 0.
#
# 2026-11-05 (correction propagation, CP-11): 5811 cl100k (+68), measured with
# tiktoken from the fixture. ``caura_manage`` gained ``send_correction`` and
# ``confirm_correction`` as ops rather than a new tool, and one ``correction_id``
# parameter: the two names in the ``op`` roll-call, one sentence on what each
# does (send's trust bar included), and the plugin-gap clause, since the plugin
# dispatches neither. Ceiling 5743 -> 5811, raised by exactly the delta, leaving 0.
#
# 2026-11-05 (handoff batons, HB-10): 5884 cl100k (+73), measured with tiktoken
# from the fixture. ``caura_list`` and ``caura_recall`` each gained an optional
# ``baton_id`` filter (memories a receiver linked to a handoff baton). Almost
# all of it is the ``anyOf`` string|null boilerplate per optional parameter; the
# description is seven words. Ceiling 5811 -> 5884, raised by exactly the
# delta, leaving 0.
#
# 2026-11-05 (handoff batons, HB-09): 5945 cl100k (+61), measured with tiktoken
# from the fixture. ``caura_manage`` gained ``read_baton`` and ``accept_baton``
# as ops rather than a new tool, and one ``baton_id`` parameter: an agent told
# about a baton on recall (``baton_notices``) and not on the bus has no other
# way to read or accept it. Two names in the ``op`` roll-call, one sentence,
# and the plugin-gap clause naming read_baton (the plugin renders the baton
# itself). Ceiling 5884 -> 5945, raised by exactly the delta, leaving 0.
#
# 2026-11-15 (tool annotations): 6295 cl100k (+350), measured with tiktoken
# from the fixture. Every tool now carries a ``title`` (as the tool's own
# ``title`` and as ``annotations.title``) and ``readOnlyHint`` /
# ``destructiveHint`` — what the Claude connector directory requires of every
# tool, and what clients use to decide which calls need confirmation, so it is
# served to every connection rather than only directory ones. No description or
# parameter changed. About 60 of the +350 are the null ``idempotentHint`` /
# ``openWorldHint`` keys the fixture's ``model_dump`` keeps and the wire omits;
# measured without nulls the delta is +290. The title is sent twice because
# clients differ in which one they read; dropping the top-level copy would save
# roughly 5 tokens a tool. Ceiling 5945 -> 6295, raised by exactly the delta,
# leaving 0. The directory surface's list (16 tools) is not under this gate:
# this fixture is the default surface's.
#
# 2026-12-26 (mcp 2.4.0): 5709 cl100k (-586), measured with tiktoken from the
# fixture. The SDK stopped publishing the ``title`` it generated from each
# parameter's name ("Op" for ``op``), which said nothing the name does not. The
# titles we set ourselves, on each tool and in its annotations, are still sent.
# No description or parameter changed. mcp's floor moved to 2.4.0 in the same
# change, because an older SDK still sends the generated titles and fails the
# live match below. Ceiling 6295 -> 5709, lowered by exactly the delta, leaving 0.
CEILING_TOKENS = 5709


def _count(path: Path) -> int:
    enc = tiktoken.get_encoding("cl100k_base")
    data = json.loads(path.read_text())
    return len(enc.encode(json.dumps(data, separators=(",", ":"))))


def test_tokens_under_ceiling():
    tokens = _count(FIXTURES / "tools_list_baseline_v1.json")
    assert tokens <= CEILING_TOKENS, (
        f"tools/list is {tokens} cl100k tokens — over the {CEILING_TOKENS} "
        "ceiling. If the growth is intentional, raise CEILING_TOKENS in "
        "tests/test_mcp_token_budget.py and document the reason."
    )


@pytest.mark.asyncio
async def test_v1_baseline_matches_live_registry():
    """Guard against a stale baseline fixture — regenerate if this fails."""
    from core_api import mcp_server

    tools = await mcp_server.mcp.list_tools()
    live = []
    for t in tools:
        # ``by_alias=True`` is what the SDK serializes onto the wire. Without it
        # this asserted on the model's Python field names, which silently became
        # snake_case in mcp 2.x — the guard would fail on an internal rename
        # while a genuine wire change slipped through.
        d = (
            t.model_dump(mode="json", by_alias=True)
            if hasattr(t, "model_dump")
            else dict(t.__dict__)
        )
        live.append(d)
    live.sort(key=lambda x: x["name"])

    baseline = json.loads((FIXTURES / "tools_list_baseline_v1.json").read_text())
    baseline.sort(key=lambda x: x["name"])
    assert live == baseline, (
        "tools/list output has drifted from tools_list_baseline_v1.json. "
        "If intentional, regenerate the fixture via the snippet in "
        "tests/fixtures/README.md (or scripts/export_tool_specs.py + the "
        "live capture script)."
    )
