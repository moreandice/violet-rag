"""文档解析与中文友好切块。PDF 保留页码，文本文件保留为无页码切块。"""

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader

from app.core.config import Settings, get_settings

SUPPORTED_EXTENSIONS = {".pdf", ".md", ".markdown", ".txt"}
SEPARATORS = ["\n\n", "\n", "。", "！", "？", "；", "，", " ", ""]


@dataclass(slots=True)
class TextChunk:
    text: str
    page_no: int | None
    seq: int


def decode_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def estimate_tokens(text: str) -> int:
    """不引入 tokenizer 依赖的粗略估算：中文约 2 字符/token。"""
    return max(1, len(text) // 2)


def split_document(
    filename: str,
    data: bytes,
    *,
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
    settings: Settings | None = None,
) -> list[TextChunk]:
    cfg = settings or get_settings()
    size = chunk_size or cfg.chunk_size
    overlap = chunk_overlap if chunk_overlap is not None else cfg.chunk_overlap
    if size < 100 or overlap < 0 or overlap >= size:
        raise ValueError("切块参数不合法：chunk_size >= 100 且 0 <= chunk_overlap < chunk_size")

    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"不支持的文件类型：{suffix or '无扩展名'}（仅支持 PDF / MD / TXT）")

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=size,
        chunk_overlap=overlap,
        separators=SEPARATORS,
        keep_separator=True,
        length_function=len,
    )
    pages = _extract_pages(suffix, data)
    chunks: list[TextChunk] = []
    seq = 0
    for page_no, text in pages:
        normalized = text.replace("\x00", "").strip()
        if not normalized:
            continue
        for piece in splitter.split_text(normalized):
            clean = piece.strip()
            if not clean:
                continue
            chunks.append(TextChunk(text=clean, page_no=page_no, seq=seq))
            seq += 1
    if not chunks:
        raise ValueError("文档没有可提取的文本（扫描版 PDF 需先做 OCR）")
    return chunks


def _extract_pages(suffix: str, data: bytes) -> list[tuple[int | None, str]]:
    if suffix == ".pdf":
        try:
            reader = PdfReader(BytesIO(data))
            if reader.is_encrypted:
                raise ValueError("PDF 已加密，无法解析")
            return [(index + 1, page.extract_text() or "") for index, page in enumerate(reader.pages)]
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f"PDF 解析失败：{exc}") from exc
    return [(None, decode_text(data))]
