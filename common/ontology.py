"""The graph ontology: which entity types and relation types exist, and how they fit.

Extraction asks the model for an ``entity_type`` from a short list and a free
``relation_type`` verb phrase, and stores whatever comes back. Over a tenant's
history that yields ``works_on``, ``working_on`` and ``contributes_to`` for one
idea, and ``company`` beside ``organization``. This module is the closed
vocabulary those strings are mapped onto:

* **Entity types** form a small tree (``ENTITY_TYPES``: type -> parent).
  Extraction produces the leaves; the inner nodes (``agent``, ``work``,
  ``entity``) exist so a relation can say "any agent" or "anything".
* **Relation types** (``RELATION_TYPES``) each carry a domain and a range: the
  entity types allowed at the ``from`` and ``to`` end.
* **Synonyms** map the spellings models actually emit onto those types. A
  relation synonym may be the INVERSE of its canonical type (``created`` is
  ``created_by`` read backwards), in which case the endpoints are swapped.

Anything that maps onto nothing, or that breaks a relation's domain or range,
becomes ``related_to`` and keeps the model's own words in ``raw_type``. Nothing
is dropped: the ontology types what it recognises and says so when it does not.

Pure functions, no I/O. The Postgres graph does not use this yet: its
``relation_type`` also feeds the single-value predicate write-back
(``SINGLE_VALUE_PREDICATES``), whose spellings this mapping would change. The
Neo4j graph (``core_api.services.neo4j_graph``) is typed through it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

ROOT_TYPE: Final = "entity"
UNKNOWN_TYPE: Final = "unknown"
FALLBACK_RELATION: Final = "related_to"

# type -> parent. ``entity`` is the root.
ENTITY_TYPES: Final[dict[str, str | None]] = {
    "entity": None,
    "agent": "entity",
    "person": "agent",
    "organization": "agent",
    "role": "entity",
    "location": "entity",
    "event": "entity",
    "work": "entity",
    "project": "work",
    "technology": "work",
    "artifact": "work",
    "identifier": "entity",
    "concept": "entity",
    # What extraction stores when it could not classify (the regex fallback).
    # It satisfies any domain or range: an unknown type is not a wrong one.
    "unknown": "entity",
}

# The types extraction may emit: the leaves of the tree. The extraction prompt
# lists exactly these ten, so a model that follows it needs no mapping at all.
EXTRACTABLE_TYPES: Final[frozenset[str]] = frozenset(
    {
        "person",
        "organization",
        "technology",
        "project",
        "concept",
        "location",
        "event",
        "identifier",
        "artifact",
        "role",
    }
)

ENTITY_TYPE_SYNONYMS: Final[dict[str, str]] = {
    # agents
    "people": "person",
    "individual": "person",
    "user": "person",
    "employee": "person",
    "customer": "person",
    "contact": "person",
    "company": "organization",
    "org": "organization",
    "organisation": "organization",
    "team": "organization",
    "department": "organization",
    "group": "organization",
    "institution": "organization",
    "vendor": "organization",
    # roles
    "title": "role",
    "job_title": "role",
    "position": "role",
    # places
    "place": "location",
    "city": "location",
    "country": "location",
    "region": "location",
    "address": "location",
    "office": "location",
    # events
    "meeting": "event",
    "incident": "event",
    "release": "event",
    "date": "event",
    # work
    "tool": "technology",
    "software": "technology",
    "library": "technology",
    "framework": "technology",
    "language": "technology",
    "programming_language": "technology",
    "platform": "technology",
    "service": "technology",
    "system": "technology",
    "database": "technology",
    "product": "artifact",
    "document": "artifact",
    "file": "artifact",
    "model": "artifact",
    "initiative": "project",
    "program": "project",
    # identifiers
    "id": "identifier",
    "code": "identifier",
    "version": "identifier",
    "ticket": "identifier",
    # concepts
    "topic": "concept",
    "idea": "concept",
    "policy": "concept",
    "skill": "concept",
}


@dataclass(frozen=True)
class RelationType:
    domain: str
    range: str


RELATION_TYPES: Final[dict[str, RelationType]] = {
    "works_on": RelationType("agent", "work"),
    "works_for": RelationType("person", "organization"),
    "member_of": RelationType("agent", "organization"),
    "manages": RelationType("agent", "entity"),
    "reports_to": RelationType("person", "person"),
    "has_role": RelationType("person", "role"),
    "created_by": RelationType("entity", "agent"),
    "owned_by": RelationType("entity", "agent"),
    "uses": RelationType("entity", "work"),
    "depends_on": RelationType("work", "work"),
    "part_of": RelationType("entity", "entity"),
    "located_in": RelationType("entity", "location"),
    "participated_in": RelationType("agent", "event"),
    "identified_by": RelationType("entity", "identifier"),
    "about": RelationType("entity", "concept"),
    FALLBACK_RELATION: RelationType("entity", "entity"),
}

# spelling -> (canonical type, inverse). ``inverse`` means the spelling reads
# the canonical relation backwards, so its endpoints are swapped.
RELATION_SYNONYMS: Final[dict[str, tuple[str, bool]]] = {
    "working_on": ("works_on", False),
    "contributes_to": ("works_on", False),
    "develops": ("works_on", False),
    "builds": ("works_on", False),
    "maintains": ("works_on", False),
    "assigned_to": ("works_on", False),
    "employed_by": ("works_for", False),
    "works_at": ("works_for", False),
    "employs": ("works_for", True),
    "belongs_to": ("member_of", False),
    "member": ("member_of", False),
    "joined": ("member_of", False),
    "leads": ("manages", False),
    "runs": ("manages", False),
    "oversees": ("manages", False),
    "supervises": ("manages", False),
    "managed_by": ("manages", True),
    "led_by": ("manages", True),
    "reports_into": ("reports_to", False),
    "is_role": ("has_role", False),
    "holds_role": ("has_role", False),
    "created": ("created_by", True),
    "authored": ("created_by", True),
    "wrote": ("created_by", True),
    "built_by": ("created_by", False),
    "authored_by": ("created_by", False),
    "written_by": ("created_by", False),
    "developed_by": ("created_by", False),
    "owns": ("owned_by", True),
    "owner_of": ("owned_by", True),
    "used_by": ("uses", True),
    "utilizes": ("uses", False),
    "relies_on": ("depends_on", False),
    "requires": ("depends_on", False),
    "needs": ("depends_on", False),
    "required_by": ("depends_on", True),
    "contains": ("part_of", True),
    "includes": ("part_of", True),
    "has_part": ("part_of", True),
    "component_of": ("part_of", False),
    "subsidiary_of": ("part_of", False),
    "lives_in": ("located_in", False),
    "based_in": ("located_in", False),
    "is_located_in": ("located_in", False),
    "headquartered_in": ("located_in", False),
    "attended": ("participated_in", False),
    "participates_in": ("participated_in", False),
    "attends": ("participated_in", False),
    "has_id": ("identified_by", False),
    "known_as": ("identified_by", False),
    "related": (FALLBACK_RELATION, False),
    "associated_with": (FALLBACK_RELATION, False),
}


@dataclass(frozen=True)
class TypedRelation:
    """One relation after typing. ``raw_type`` is what the model wrote."""

    from_entity: str
    relation_type: str
    to_entity: str
    raw_type: str


def _norm(raw: str | None) -> str:
    """Shape only: lower case, words joined by ``_``, nothing else."""
    if not raw:
        return ""
    norm = re.sub(r"[\s\-]+", "_", str(raw).strip().lower())
    return re.sub(r"[^a-z0-9_]", "", norm).strip("_")


def entity_type(raw: str | None) -> str:
    """The ontology type for an extracted ``entity_type``; ``unknown`` if none fits."""
    norm = _norm(raw)
    if norm in EXTRACTABLE_TYPES:
        return norm
    return ENTITY_TYPE_SYNONYMS.get(norm, UNKNOWN_TYPE)


def ancestors(type_: str) -> list[str]:
    """``type_`` and every type above it, nearest first: person -> agent -> entity."""
    chain: list[str] = []
    current: str | None = type_ if type_ in ENTITY_TYPES else UNKNOWN_TYPE
    while current is not None:
        chain.append(current)
        current = ENTITY_TYPES[current]
    return chain


def is_a(type_: str, ancestor: str) -> bool:
    """Whether ``type_`` is ``ancestor`` or below it. ``unknown`` is anything."""
    return type_ == UNKNOWN_TYPE or ancestor in ancestors(type_)


def relation(from_entity: str, raw_type: str, to_entity: str, *, from_type: str, to_type: str) -> TypedRelation:
    """Type one extracted relation; endpoint types are ontology types.

    An unrecognised spelling, or one whose domain or range the endpoints do not
    satisfy, becomes ``related_to`` in its original direction.
    """
    norm = _norm(raw_type)
    if norm in RELATION_TYPES:
        canonical, inverse = norm, False
    elif norm in RELATION_SYNONYMS:
        canonical, inverse = RELATION_SYNONYMS[norm]
    else:
        return TypedRelation(from_entity, FALLBACK_RELATION, to_entity, raw_type)
    src, dst, src_type, dst_type = (
        (to_entity, from_entity, to_type, from_type) if inverse else (from_entity, to_entity, from_type, to_type)
    )
    spec = RELATION_TYPES[canonical]
    if not (is_a(src_type, spec.domain) and is_a(dst_type, spec.range)):
        return TypedRelation(from_entity, FALLBACK_RELATION, to_entity, raw_type)
    return TypedRelation(src, canonical, dst, raw_type)
