from __future__ import annotations

from collections import defaultdict

from data_pipeline.normalizer import normalize_dosage_form, normalize_strength, normalize_text


def duplicate_key(rec: dict) -> tuple[str, str, str, str]:
    """Same brand + strength + form + manufacturer => likely duplicate product."""
    return (
        normalize_text(rec.get("brand_name")),
        normalize_strength(rec.get("strength")),
        normalize_dosage_form(rec.get("dosage_form")),
        normalize_text(rec.get("manufacturer")),
    )


def group_duplicates(records: list[dict]) -> list[list[dict]]:
    """Return groups with >1 record. Nothing is dropped: callers decide how to link them,
    and every original source_record_id stays on its own record."""
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in records:
        k = duplicate_key(r)
        if k[0]:
            groups[k].append(r)
    return [g for g in groups.values() if len(g) > 1]
