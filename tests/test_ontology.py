"""``common.ontology``: the closed vocabulary the Neo4j graph is typed with."""

from __future__ import annotations

import re

import pytest

from common import ontology as o
from core_api.services.entity_extraction import EXTRACTION_PROMPT

# ── the vocabulary holds together ─────────────────────────────────────────


def test_every_type_reaches_the_root():
    for type_ in o.ENTITY_TYPES:
        assert o.ancestors(type_)[-1] == o.ROOT_TYPE


def test_entity_synonyms_land_on_extractable_types():
    assert set(o.ENTITY_TYPE_SYNONYMS.values()) <= o.EXTRACTABLE_TYPES


def test_extractable_types_are_leaves_of_the_tree():
    parents = {p for p in o.ENTITY_TYPES.values() if p}
    assert set(o.ENTITY_TYPES) >= o.EXTRACTABLE_TYPES
    assert not (o.EXTRACTABLE_TYPES & parents)


def test_relation_domains_and_ranges_are_types():
    for spec in o.RELATION_TYPES.values():
        assert spec.domain in o.ENTITY_TYPES
        assert spec.range in o.ENTITY_TYPES


def test_relation_synonyms_land_on_relation_types():
    assert {canonical for canonical, _ in o.RELATION_SYNONYMS.values()} <= set(
        o.RELATION_TYPES
    )
    assert not (set(o.RELATION_SYNONYMS) & set(o.RELATION_TYPES))


def test_extractable_types_are_the_ones_the_prompt_asks_for():
    line = re.search(r"- entity_type: one of (.+)", EXTRACTION_PROMPT)
    assert line is not None
    assert {t.strip() for t in line.group(1).split(",")} == o.EXTRACTABLE_TYPES


# ── entity types ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("person", "person"),
        ("Organization", "organization"),
        ("company", "organization"),
        ("Job Title", "role"),
        ("programming-language", "technology"),
        ("unknown", "unknown"),
        ("spaceship", "unknown"),
        ("", "unknown"),
        (None, "unknown"),
    ],
)
def test_entity_type(raw, expected):
    assert o.entity_type(raw) == expected


def test_ancestors_and_is_a():
    assert o.ancestors("person") == ["person", "agent", "entity"]
    assert o.is_a("person", "agent")
    assert o.is_a("project", "work")
    assert not o.is_a("location", "agent")
    assert o.is_a("unknown", "agent")


# ── relations ─────────────────────────────────────────────────────────────


def _rel(from_type: str, raw: str, to_type: str) -> o.TypedRelation:
    return o.relation("a", raw, "b", from_type=from_type, to_type=to_type)


def test_a_canonical_relation_passes_through():
    assert _rel("person", "works_on", "project") == o.TypedRelation(
        "a", "works_on", "b", "works_on"
    )


def test_a_synonym_is_mapped_and_keeps_the_raw_spelling():
    assert _rel("person", "Working On", "project") == o.TypedRelation(
        "a", "works_on", "b", "Working On"
    )


def test_an_inverse_synonym_swaps_the_endpoints():
    # "alice created the report" is "report created_by alice".
    assert _rel("person", "created", "artifact") == o.TypedRelation(
        "b", "created_by", "a", "created"
    )


def test_an_unknown_spelling_falls_back_to_related_to():
    assert _rel("person", "admires", "person") == o.TypedRelation(
        "a", "related_to", "b", "admires"
    )


def test_a_domain_violation_falls_back_in_the_original_direction():
    # A location cannot work for anyone.
    assert _rel("location", "works_for", "organization").relation_type == "related_to"


def test_a_range_violation_falls_back():
    # A person is not located in a project.
    assert _rel("person", "located_in", "project").relation_type == "related_to"


def test_unknown_endpoints_satisfy_any_domain():
    assert _rel("unknown", "works_on", "unknown").relation_type == "works_on"


def test_subtypes_satisfy_their_parent_domain():
    # works_on's domain is "agent": an organization works on a project too.
    assert _rel("organization", "works_on", "project").relation_type == "works_on"
