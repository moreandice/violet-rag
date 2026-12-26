"""引用解析与 SSE 编码测试。"""

from app.services.sse import build_citations, extract_citation_ids, sse_event


def test_extract_citation_ids_dedupes_and_keeps_order() -> None:
    answer = "结论 A。[chunk:9] 补充 B。[chunk:3] 再次 A。[chunk:9]"
    assert extract_citation_ids(answer) == [9, 3]
    assert extract_citation_ids("没有引用") == []


def test_build_citations_only_keeps_evidence_backed_ids() -> None:
    evidence = [
        {"chunk_id": 3, "document_id": 1, "filename": "手册.md", "page_no": 2, "seq": 1, "score": 0.8, "text": "证据三", "snippet": "证据三"},
        {"chunk_id": 7, "document_id": 2, "filename": "规范.md", "page_no": None, "seq": 0, "score": 0.7, "text": "证据七"},
    ]
    answer = "有证据的引用。[chunk:3] 编造的引用。[chunk:999] 重复。[chunk:3]"

    citations = build_citations(answer, evidence)

    assert [item["chunk_id"] for item in citations] == [3]
    assert citations[0]["filename"] == "手册.md"
    assert citations[0]["page_no"] == 2
    assert citations[0]["text"] == "证据三"


def test_build_citations_skips_malformed_evidence() -> None:
    citations = build_citations("见 [chunk:1]", [{"no_id": True}, {"chunk_id": "bad"}])
    assert citations == []


def test_sse_event_frames_json_payload() -> None:
    frame = sse_event("token", {"text": "你好"})
    assert frame.startswith("event: token\ndata: ")
    assert frame.endswith("\n\n")
    assert '"text": "你好"' in frame
