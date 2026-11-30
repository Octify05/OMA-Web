from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Overlap:
    ingredient: str
    medicines: tuple[str, ...]  # display names


def find_duplicate_ingredients(medicines: dict[str, list[str]]) -> list[Overlap]:
    """medicines: display name -> normalized active ingredient list.
    Reports ingredients present in 2+ distinct saved medicines. Makes NO dosage or safety
    judgement; absence of overlap is not a statement of safety."""
    by_ing: dict[str, list[str]] = {}
    for name, ings in medicines.items():
        for ing in set(ings):
            by_ing.setdefault(ing, []).append(name)
    return [Overlap(i, tuple(sorted(n))) for i, n in sorted(by_ing.items()) if len(n) > 1]


def is_combination(ingredients: list[str]) -> bool:
    return len(set(ingredients)) > 1
