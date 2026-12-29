"""What a digest is: its JSON schema, its validation and its cleaning; and the demo."""
import logging
import re
from datetime import date

import private_files


def obj(properties):
    return {"type": "object", "properties": properties,
            "required": list(properties), "additionalProperties": False}


TEXT = {"type": "string"}
SCHEMA = obj({
    "status": {"type": "string", "enum": ["ok", "no_news", "partial", "failed"]},
    "summary": TEXT,
    "coverage": {"type": "array", "items": TEXT},
    "items": {"type": "array", "items": obj({
        "title": TEXT, "author": TEXT,
        "published_date": {"type": ["string", "null"]},
        "summary": TEXT, "interest": TEXT, "claim_status": TEXT, "limits": TEXT,
        "sources": {"type": "array", "items": obj({"label": TEXT, "url": TEXT})}
    })}
})
ITEM_SCHEMA = SCHEMA["properties"]["items"]["items"]
LEAD_REVIEW_SCHEMA = obj({
    'digest': SCHEMA,
    'reviews': {'type': 'array', 'items': obj({
        'id': TEXT, 'decision': {'type': 'string', 'enum': ['included', 'excluded', 'pending']},
        'reason': TEXT, 'primary_url': {'type': ['string', 'null']},
    })},
})


def validate(value, schema=SCHEMA, where="edition"):
    """Validate the JSON Schema subset used here, without third-party dependencies."""
    types = schema["type"]
    types = types if isinstance(types, list) else [types]
    if value is None and "null" in types:
        return
    typename = {dict: "object", list: "array", str: "string"}.get(type(value))
    if typename not in types:
        raise ValueError(where + ": wrong type")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(where + ": unknown value")
    if isinstance(value, dict):
        if set(value) != set(schema["properties"]):
            raise ValueError(where + ": missing or unexpected fields")
        for key, child in schema["properties"].items():
            validate(value[key], child, where + "." + key)
    elif isinstance(value, list):
        if len(value) > 60:
            raise ValueError(where + ": list too long")
        for index, item in enumerate(value):
            validate(item, schema["items"], where + "[" + str(index) + "]")
    elif not value.strip() or len(value) > 12000 or "\x00" in value:
        raise ValueError(where + ": empty, too long or invalid text")


def validate_item(item, today):
    validate(item, ITEM_SCHEMA, "item")
    published = item["published_date"]
    if published is not None:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", published):
            raise ValueError("Expected date: YYYY-MM-DD")
        if date.fromisoformat(published) > today:
            raise ValueError("Publication date in the future")
    if not 1 <= len(item["sources"]) <= 8:
        raise ValueError("Each item must have one to eight sources")
    for source in item["sources"]:
        private_files.safe_url(source["url"])


def validate_digest(digest, today):
    validate(digest)
    if len(digest["items"]) > 6 or not digest["coverage"]:
        raise ValueError("At most six items; coverage is required")
    if digest["status"] == "ok" and not digest["items"]:
        raise ValueError("An ok edition must contain at least one item")
    if digest["status"] == "no_news" and digest["items"]:
        raise ValueError("A no_news edition must not contain items")
    for item in digest["items"]:
        validate_item(item, today)


def keep_items(digest, items, reason):
    """Replace the items of a digest; when some were removed, say so in its coverage."""
    removed = len(digest["items"]) - len(items)
    if not removed:
        return dict(digest, items=items)
    # An ok edition needs an item: without any left, the research is only partial.
    status = "partial" if digest["status"] == "ok" and not items else digest["status"]
    return dict(digest, items=items, status=status, coverage=digest["coverage"][:59] + [
        "Research entries omitted from this edition: %d (%s)." % (removed, reason)])


def clean_digest(digest, today):
    """Drop the invalid sources and items of a Codex answer, with a warning, and keep the rest.

    What remains must still pass validate_digest.
    """
    if not isinstance(digest, dict) or not all(
            isinstance(digest.get(key), list) for key in ("items", "coverage")):
        return digest
    items = []
    for item in digest["items"][:60]:
        try:
            sources = []
            for source in item["sources"]:
                try:
                    validate(source, ITEM_SCHEMA["properties"]["sources"]["items"], "source")
                    private_files.safe_url(source["url"])
                    sources.append(source)
                except ValueError as exc:
                    logging.warning("Source dropped from an item (%s)", exc)
            item = dict(item, sources=sources[:8])
            validate_item(item, today)
            items.append(item)
        except (ValueError, KeyError, TypeError) as exc:
            logging.warning("Item dropped (%s)", exc)
    digest = dict(digest, coverage=[line for line in digest["coverage"]
                                    if isinstance(line, str) and line.strip()][:60])
    return keep_items(digest, items[:6], "invalid or surplus data")


def demo_digest():
    """Demonstrate the panels without inventing news about real people."""
    common = {"author": "Fictional example", "published_date": None,
              "claim_status": "Layout example only. No scientific claim is being made.",
              "limits": "No sources were consulted. All text on this preview page is illustrative.",
              "sources": [{"label": "Placeholder source — not a research paper",
                           "url": "https://example.org/"}]}
    return {"status": "ok",
            "summary": "A compact view of the day's research. Open an entry for its summary, "
                       "mathematical relevance and sources. This fictional edition illustrates "
                       "the layout; it does not report any actual research.",
            "coverage": ["No sources were consulted. This is not a research digest.",
                         "The live edition will describe the sources accessed and any gaps in coverage."],
            "items": [dict(common, title="Example: a new proof, with its precise scope",
                           summary="The main finding appears here, together with the problem it addresses "
                                   "and the assumptions under which it holds. The summary stays separate "
                                   "from the assessment of the evidence.",
                           interest="Explain what changes for a working mathematician: a new result, "
                                    "a useful method, or a promising direction worth checking."),
                      dict(common, title="Example: formal verification and what was checked",
                           summary="A second panel illustrates a discussion of formalization. Its sources "
                                   "would distinguish an author's announcement from code that has actually been checked.",
                           interest="Make the scope of a formalization explicit, including its definitions, "
                                    "hypotheses and remaining assumptions."),
                      dict(common, title="Example: a practical tool for mathematical research",
                           summary="A third panel illustrates a practical research workflow. An actual entry "
                                   "would point to the original documentation or code rather than promotional reposts.",
                           interest="Describe the task the tool supports and the limitations that matter in practice.")]}
