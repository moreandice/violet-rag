"""引用解析与 SSE 帧编码。"""

import json
import re
from collections.abc import Iterable
from typing import Any

CITATION_RE = re.compile(r"\[chunk:(\d+)\]")


def extract_citation_ids(answer: str) -> list[int]:
    seen: set[int] = set()
    ordered: list[int] = []
    for match in CITATION_RE.finditer(answer):
        chunk_id = int(match.group(1))
        if chunk_id not in seen:
            seen.add(chunk_id)
            ordered.append(chunk_id)
    return ordered


def build_citations(answer: str, evidence: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """只保留既有引用标记、又确实出现在本轮 tool evidence 中的 chunk。"""
    evidence_map: dict[int, dict[str, Any]] = {}
    for item in evidence:
        try:
            evidence_map[int(item["chunk_id"])] = item
        except (KeyError, TypeError, ValueError):
            continue
    citations: list[dict[str, Any]] = []
    for chunk_id in extract_citation_ids(answer):
        item = evidence_map.get(chunk_id)
        if item is None:
            continue
        snippet = str(item.get("snippet") or item.get("text") or "")
        full_text = str(item.get("text") or snippet)
        citations.append(
            {
                "chunk_id": chunk_id,
                "document_id": int(item.get("document_id") or 0),
                "filename": str(item.get("filename") or "未知文档"),
                "page_no": item.get("page_no"),
                "seq": int(item.get("seq") or 0),
                "score": float(item.get("score") or 0.0),
                "snippet": snippet[:600],
                "text": full_text[:2000],
            }
        )
    return citations


def sse_event(event: str, data: Any) -> str:
    payload = json.dumps(data, ensure_ascii=False, default=str)
    return f"event: {event}\ndata: {payload}\n\n"
