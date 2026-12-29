from __future__ import annotations

import json
import re

from anime_ai.ai.memory import store


def search_project_memory(project_id: str, query: str, limit: int = 10) -> list[dict]:
    terms = [term.casefold() for term in re.findall(r"[\w'-]+", query) if len(term) > 1]
    if not terms:
        return []
    results = []
    for item in store.list_project_memory(project_id):
        haystack = " ".join([item["name"], json.dumps(item["content"], ensure_ascii=False)]).casefold()
        score = sum(haystack.count(term) * (3 if term in item["name"].casefold() else 1) for term in terms)
        if score:
            results.append({**item, "relevance_score": score})
    return sorted(results, key=lambda item: (-item["relevance_score"], item["entity_type"], item["name"]))[:max(1, min(50, limit))]
