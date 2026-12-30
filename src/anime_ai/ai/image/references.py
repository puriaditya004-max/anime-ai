from __future__ import annotations

import re

from anime_ai.ai.storyboard.engine import StoryboardShot


_POSE_ALIASES = {
    "happy": ("happy", "smile", "smiles", "laugh", "laughs", "joyful"),
    "sad": ("sad", "cry", "cries", "sorrowful", "grief"),
    "angry": ("angry", "furious", "rage", "enraged"),
    "fighting": ("fight", "fights", "fighting", "attack", "attacks", "combat"),
    "running": ("run", "runs", "running", "sprint", "sprints", "chase", "chases"),
    "sitting": ("sit", "sits", "sitting", "seated"),
}


def select_reference_labels(
    shot: StoryboardShot,
    available_labels: list[str] | tuple[str, ...],
    *,
    limit: int = 2,
) -> list[str]:
    """Pick pose/emotion references first, then neutral identity views."""
    if limit <= 0:
        return []
    labels = list(dict.fromkeys(label.strip() for label in available_labels if label.strip()))
    if not labels:
        return []

    description = " ".join((shot.emotion or "", shot.action or "")).casefold()
    words = set(re.findall(r"[a-z0-9]+", description))
    ranked = []
    for index, label in enumerate(labels):
        normalized = label.casefold()
        aliases = _POSE_ALIASES.get(normalized, (normalized,))
        match = any(
            all(word in words for word in re.findall(r"[a-z0-9]+", alias))
            for alias in aliases
        )
        if match:
            ranked.append((0, index, label))
        elif normalized in {"front", "full body", "close-up"}:
            ranked.append((1, index, label))
    ranked.sort()
    return [label for _priority, _index, label in ranked[:limit]]
