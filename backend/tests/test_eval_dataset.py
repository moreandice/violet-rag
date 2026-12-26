"""评测集与评测工具的离线测试（不连服务、不调 LLM）。"""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from eval.harness import (  # noqa: E402
    citation_hit,
    is_refusal,
    load_corpus,
    load_dataset,
    validate_dataset,
)
from eval.judge import parse_verdict  # noqa: E402


def test_dataset_has_60_items_with_40_answerable_and_20_unanswerable() -> None:
    items = load_dataset()
    assert len(items) == 60
    assert sum(1 for item in items if item["answerable"]) == 40
    assert sum(1 for item in items if not item["answerable"]) == 20


def test_dataset_validation_passes_and_evidence_is_grounded_in_corpus() -> None:
    items = load_dataset()
    corpus = load_corpus()

    errors, grounded = validate_dataset(items, corpus)

    assert errors == []
    assert grounded == 40
    assert set(corpus) == {"员工手册.md", "IT安全规范.md"}


def test_validation_detects_broken_evidence_terms() -> None:
    items = load_dataset()
    corpus = load_corpus()
    items[0]["evidence_terms"] = ["语料中根本不存在的词"]

    errors, grounded = validate_dataset(items, corpus)

    assert grounded == 39
    assert any("一个都找不到" in error for error in errors)


def test_refusal_heuristic() -> None:
    assert is_refusal("资料中没有提及该信息，无法回答。") is True
    assert is_refusal("根据当前文档无法确认。") is True
    assert is_refusal("根据员工手册，年假为 7 天。[chunk:3]") is False


def test_verbose_refusal_is_still_refusal() -> None:
    answer = (
        "检索结果中未发现关于通勤班车的任何信息。所有返回的片段均涉及考勤、请假、薪酬福利与差旅报销，"
        "没有通勤交通条款，也没有班车路线、发车时间或站点安排。接着又检查了办公行政与员工关怀章节，"
        "仍没有相关描述。因此根据当前文档无法确认公司是否提供通勤班车及具体路线，"
        "建议查阅公司行政制度、员工交通福利说明，或直接联系行政部核实最新的班车路线与发车时间安排。"
    )
    assert len(answer) > 160
    assert is_refusal(answer) is True


def test_citation_hit_matches_evidence_text() -> None:
    citations = [{"text": "一线城市每人每晚不超过 600 元", "snippet": ""}]
    assert citation_hit(citations, ["600 元"]) is True
    assert citation_hit(citations, ["800 元"]) is False
    assert citation_hit([], ["600 元"]) is False


def test_parse_judge_verdict_extracts_json_from_fences() -> None:
    verdict = parse_verdict('```json\n{"verdict": "correct", "reason": "与参考答案一致"}\n```')
    assert verdict.verdict == "correct"
    assert verdict.reason == "与参考答案一致"


def test_parse_judge_verdict_falls_back_to_incorrect() -> None:
    assert parse_verdict("我无法判断").verdict == "incorrect"
    assert parse_verdict('{"verdict": "unknown"}').verdict == "incorrect"
