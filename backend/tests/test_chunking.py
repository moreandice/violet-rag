"""切块与文本解码的离线测试。"""

import pytest

from app.services.chunking import decode_text, split_document


def test_split_markdown_produces_numbered_chunks() -> None:
    text = "# 员工手册\n\n" + "正式员工每年享有 5 天带薪年假。\n" * 40
    chunks = split_document("handbook.md", text.encode("utf-8"), chunk_size=200, chunk_overlap=30)

    assert len(chunks) > 1
    assert [item.seq for item in chunks] == list(range(len(chunks)))
    assert all(item.page_no is None for item in chunks)
    assert all(len(item.text) <= 240 for item in chunks)
    assert all(item.text for item in chunks)


def test_decode_text_falls_back_to_gb18030() -> None:
    raw = "差旅报销需要发票原件。".encode("gb18030")
    assert decode_text(raw) == "差旅报销需要发票原件。"


def test_split_document_rejects_unsupported_suffix() -> None:
    with pytest.raises(ValueError, match="不支持的文件类型"):
        split_document("report.docx", b"hello")


def test_split_document_rejects_empty_text() -> None:
    with pytest.raises(ValueError, match="没有可提取的文本"):
        split_document("empty.txt", b"   \n\t")


def test_split_document_validates_chunk_params() -> None:
    with pytest.raises(ValueError, match="切块参数不合法"):
        split_document("a.txt", b"hello", chunk_size=50)
    with pytest.raises(ValueError, match="切块参数不合法"):
        split_document("a.txt", b"hello", chunk_size=200, chunk_overlap=200)
