"""violet-rag 一键评测脚本（仅依赖标准库；LLM Judge 时按需导入 langchain-openai）。

用法（在仓库根目录）：
    python -m eval.harness --dry-run                         # 只校验评测集与语料，不连服务
    python -m eval.harness --base-url http://127.0.0.1:8000  # 端到端评测并写报告
"""

from __future__ import annotations

import argparse
import json
import math
import mimetypes
import os
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DATASET_PATH = ROOT / "eval" / "dataset" / "qa.jsonl"
CORPUS_DIR = ROOT / "eval" / "corpus"
REPORT_PATH = ROOT / "eval" / "reports" / "latest.md"
DETAILS_PATH = ROOT / "eval" / "reports" / "latest.jsonl"
ENV_PATH = ROOT / ".env"

EXPECTED_TOTAL = 60
EXPECTED_ANSWERABLE = 40
EXPECTED_UNANSWERABLE = 20

# 拒答话术关键词（不限制回答长度：模型常先给检索结论，再明确写“无法确认”）。
REFUSAL_PATTERNS = (
    "未提及",
    "没有提及",
    "未找到",
    "没有找到",
    "未发现",
    "没有发现",
    "未包含",
    "未提供",
    "未明确说明",
    "无法回答",
    "无法确认",
    "不能确认",
    "无法确定",
    "无法判断",
    "没有相关",
    "资料中没有",
    "文档中没有",
    "知识库中未",
    "不足以回答",
    "没有足够",
    "无法从",
)


class DatasetError(RuntimeError):
    """评测集文件格式错误。"""


class EvalHttpError(RuntimeError):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(f"HTTP {status}: {detail}")
        self.status = status
        self.detail = detail


def load_dataset(path: Path = DATASET_PATH) -> list[dict[str, Any]]:
    if not path.exists():
        raise DatasetError(f"评测集不存在：{path}")
    items: list[dict[str, Any]] = []
    for line_no, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError as exc:
            raise DatasetError(f"第 {line_no} 行不是合法 JSON：{exc}") from None
        if not isinstance(item, dict):
            raise DatasetError(f"第 {line_no} 行不是 JSON 对象")
        items.append(item)
    return items


def load_corpus(corpus_dir: Path = CORPUS_DIR) -> dict[str, str]:
    texts: dict[str, str] = {}
    if not corpus_dir.exists():
        return texts
    for path in sorted(corpus_dir.iterdir()):
        if path.suffix.lower() in {".md", ".markdown", ".txt"}:
            texts[path.name] = path.read_text(encoding="utf-8")
    return texts


def validate_dataset(
    items: list[dict[str, Any]], corpus: dict[str, str]
) -> tuple[list[str], int]:
    """返回 (错误列表, 证据词可溯源的可答题数)。"""
    errors: list[str] = []
    if len(items) != EXPECTED_TOTAL:
        errors.append(f"题目总数应为 {EXPECTED_TOTAL}，实际为 {len(items)}")

    ids = [str(item.get("id") or "") for item in items]
    questions = [str(item.get("question") or "").strip() for item in items]
    if len(set(ids)) != len(ids):
        errors.append("存在重复的题目 id")
    if len(set(questions)) != len(questions):
        errors.append("存在重复的题目文本")

    answerable = [item for item in items if item.get("answerable") is True]
    unanswerable = [item for item in items if item.get("answerable") is False]
    if len(answerable) != EXPECTED_ANSWERABLE:
        errors.append(f"可答题应为 {EXPECTED_ANSWERABLE}，实际为 {len(answerable)}")
    if len(unanswerable) != EXPECTED_UNANSWERABLE:
        errors.append(f"不可答题应为 {EXPECTED_UNANSWERABLE}，实际为 {len(unanswerable)}")
    if not corpus:
        errors.append(f"语料目录为空或不存在：{CORPUS_DIR}")

    grounded = 0
    for position, item in enumerate(items, start=1):
        label = str(item.get("id") or f"#{position}")
        if not isinstance(item.get("id"), str) or not item["id"].strip():
            errors.append(f"{label}: 缺少字符串 id")
        if not isinstance(item.get("question"), str) or not item["question"].strip():
            errors.append(f"{label}: 缺少 question")
        if not isinstance(item.get("answerable"), bool):
            errors.append(f"{label}: answerable 必须为布尔值")
            continue
        if not isinstance(item.get("reference"), str) or not item["reference"].strip():
            errors.append(f"{label}: 缺少 reference")

        terms = item.get("evidence_terms")
        if not isinstance(terms, list) or any(not isinstance(term, str) for term in terms):
            errors.append(f"{label}: evidence_terms 必须为字符串数组")
            continue

        source = item.get("source")
        if item["answerable"]:
            if not terms:
                errors.append(f"{label}: 可答题缺少 evidence_terms")
                continue
            if not isinstance(source, str) or source not in corpus:
                errors.append(f"{label}: source={source!r} 不在语料目录中")
                continue
            if any(term and term in corpus[source] for term in terms):
                grounded += 1
            else:
                errors.append(f"{label}: evidence_terms 在 {source} 中一个都找不到")
        else:
            if terms:
                errors.append(f"{label}: 不可答题不应带 evidence_terms")
            if source is not None:
                errors.append(f"{label}: 不可答题的 source 应为 null")

    return errors, grounded


def load_env_file(path: Path = ENV_PATH) -> None:
    """把仓库根目录 .env 的键值写入 os.environ（不覆盖已有环境变量）。"""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _json_request(
    method: str,
    url: str,
    *,
    payload: Any = None,
    token: str | None = None,
    timeout: float = 60.0,
) -> Any:
    headers = {"Accept": "application/json"}
    data: bytes | None = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
            return json.loads(raw.decode("utf-8")) if raw else None
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:400]
        raise EvalHttpError(exc.code, detail) from None
    except urllib.error.URLError as exc:
        raise EvalHttpError(0, f"无法连接 {url}（{exc.reason}）") from None


def login_or_register(base_url: str, email: str, password: str) -> str:
    try:
        data = _json_request(
            "POST", f"{base_url}/api/auth/register", payload={"email": email, "password": password}
        )
    except EvalHttpError as exc:
        if exc.status != 409:
            raise
        data = _json_request(
            "POST", f"{base_url}/api/auth/login", payload={"email": email, "password": password}
        )
    token = str((data or {}).get("access_token") or "")
    if not token:
        raise RuntimeError("登录/注册成功但没有返回 access_token")
    return token


def upload_document(base_url: str, token: str, path: Path) -> dict[str, Any]:
    boundary = f"----violet-eval-{uuid.uuid4().hex}"
    content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    ascii_name = path.name.encode("ascii", "replace").decode("ascii").replace('"', "_") or "corpus.md"
    quoted = urllib.parse.quote(path.name)
    disposition = f'form-data; name="file"; filename="{ascii_name}"; filename*=UTF-8\'\'{quoted}'
    head = (
        f"--{boundary}\r\n"
        f"Content-Disposition: {disposition}\r\n"
        f"Content-Type: {content_type}\r\n\r\n"
    ).encode("utf-8")
    tail = f"\r\n--{boundary}--\r\n".encode("utf-8")
    body = head + path.read_bytes() + tail
    request = urllib.request.Request(
        f"{base_url}/api/documents",
        data=body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:400]
        raise EvalHttpError(exc.code, detail) from None
    except urllib.error.URLError as exc:
        raise EvalHttpError(0, f"上传失败：{exc.reason}") from None


def wait_documents_ready(
    base_url: str, token: str, document_ids: list[int], timeout: float = 300.0
) -> dict[int, dict[str, Any]]:
    deadline = time.monotonic() + timeout
    wanted = set(document_ids)
    last_status: dict[int, str] = {}
    while True:
        documents = _json_request("GET", f"{base_url}/api/documents", token=token) or []
        by_id = {int(item["id"]): item for item in documents}
        pending: list[int] = []
        for doc_id in wanted:
            doc = by_id.get(doc_id)
            if doc is None:
                raise RuntimeError(f"文档 {doc_id} 上传后未出现在文档列表中")
            status = str(doc.get("status") or "")
            last_status[doc_id] = status
            if status == "failed":
                raise RuntimeError(f"文档「{doc.get('filename')}」解析失败：{doc.get('error')}")
            if status != "ready":
                pending.append(doc_id)
        if not pending:
            return {doc_id: by_id[doc_id] for doc_id in wanted}
        if time.monotonic() > deadline:
            raise RuntimeError(f"等待文档就绪超时：{last_status}")
        time.sleep(2.0)


def stream_question(
    base_url: str,
    token: str,
    question: str,
    document_ids: list[int] | None,
    timeout: float = 180.0,
) -> dict[str, Any]:
    """调用 /api/chat/stream，解析 SSE 并汇总答案、引用、trace 与耗时。"""
    payload = {"question": question, "conversation_id": None, "document_ids": document_ids}
    request = urllib.request.Request(
        f"{base_url}/api/chat/stream",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
            "Authorization": f"Bearer {token}",
        },
        method="POST",
    )
    started = time.perf_counter()
    answer_parts: list[str] = []
    citations: list[dict[str, Any]] = []
    traces: list[dict[str, Any]] = []
    done: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    meta: dict[str, Any] | None = None
    first_token_client_ms: int | None = None

    def dispatch(event: str, data: Any) -> None:
        nonlocal done, error, meta, first_token_client_ms
        if event == "token":
            if first_token_client_ms is None:
                first_token_client_ms = int((time.perf_counter() - started) * 1000)
            answer_parts.append(str((data or {}).get("text") or ""))
        elif event == "trace":
            traces.append((data or {}).get("trace") or {})
        elif event == "citations":
            citations.extend((data or {}).get("citations") or [])
        elif event == "meta":
            meta = data or {}
        elif event == "done":
            done = data or {}
        elif event == "error":
            error = data or {}

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            event = "message"
            data_lines: list[str] = []

            def flush() -> None:
                nonlocal event, data_lines
                if data_lines:
                    raw = "\n".join(data_lines)
                    try:
                        dispatch(event, json.loads(raw))
                    except json.JSONDecodeError:
                        pass
                event = "message"
                data_lines = []

            for raw_line in response:
                line = raw_line.decode("utf-8", "replace").rstrip("\r\n")
                if not line:
                    flush()
                elif line.startswith("event:"):
                    event = line[6:].strip()
                elif line.startswith("data:"):
                    data_lines.append(line[5:].lstrip())
            flush()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:400]
        raise EvalHttpError(exc.code, detail) from None
    except urllib.error.URLError as exc:
        raise EvalHttpError(0, f"聊天请求失败：{exc.reason}") from None

    elapsed_client_ms = int((time.perf_counter() - started) * 1000)
    answer = str((done or {}).get("answer") or "".join(answer_parts))
    return {
        "meta": meta,
        "answer": answer,
        "citations": citations,
        "trace_count": len(traces),
        "steps": int((done or {}).get("steps") or 0),
        "first_token_ms": (done or {}).get("first_token_ms") or first_token_client_ms,
        "elapsed_ms": int((done or {}).get("elapsed_ms") or elapsed_client_ms),
        "error": error,
    }


# ---------------------------------------------------------------------------
# 指标计算
# ---------------------------------------------------------------------------


def is_refusal(answer: str) -> bool:
    """按拒答话术判定。详细拒答（先复述检索结果、再明确无法确认）同样算拒答。"""
    text = answer or ""
    return any(pattern in text for pattern in REFUSAL_PATTERNS)


def citation_hit(citations: list[dict[str, Any]], terms: list[str]) -> bool:
    for citation in citations:
        text = f"{citation.get('text') or ''}\n{citation.get('snippet') or ''}"
        if any(term and term in text for term in terms):
            return True
    return False


def percentile(values: list[int], p: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(p / 100.0 * len(ordered)))
    return ordered[min(rank, len(ordered)) - 1]


@dataclass(slots=True)
class Metrics:
    total: int = 0
    answerable_total: int = 0
    unanswerable_total: int = 0
    citation_hits: int = 0
    refusals_on_unanswerable: int = 0
    false_refusals: int = 0
    errors: int = 0
    judge_correct: int = 0
    judge_partial: int = 0
    judge_incorrect: int = 0
    judge_ran: bool = False
    avg_citations: float = 0.0
    avg_steps: float = 0.0
    first_token_p50: int | None = None
    first_token_p95: int | None = None
    elapsed_p50: int | None = None
    elapsed_p95: int | None = None


def compute_metrics(records: list[dict[str, Any]]) -> Metrics:
    metrics = Metrics(total=len(records))
    answerable = [r for r in records if r["answerable"]]
    unanswerable = [r for r in records if not r["answerable"]]
    metrics.answerable_total = len(answerable)
    metrics.unanswerable_total = len(unanswerable)
    metrics.citation_hits = sum(1 for r in answerable if r.get("citation_hit"))
    metrics.false_refusals = sum(1 for r in answerable if r.get("refusal"))
    metrics.refusals_on_unanswerable = sum(1 for r in unanswerable if r.get("refusal"))
    metrics.errors = sum(1 for r in records if r.get("error"))
    metrics.avg_citations = (
        statistics.fmean(len(r.get("citations") or []) for r in answerable) if answerable else 0.0
    )
    metrics.avg_steps = (
        statistics.fmean(int(r.get("steps") or 0) for r in answerable) if answerable else 0.0
    )

    judge_records = [r for r in answerable if r.get("judge")]
    if judge_records:
        metrics.judge_ran = True
        for record in judge_records:
            verdict = record["judge"].get("verdict")
            if verdict == "correct":
                metrics.judge_correct += 1
            elif verdict == "partial":
                metrics.judge_partial += 1
            else:
                metrics.judge_incorrect += 1

    first_tokens = [int(r["first_token_ms"]) for r in records if r.get("first_token_ms") is not None]
    elapsed = [int(r["elapsed_ms"]) for r in records if r.get("elapsed_ms") is not None]
    metrics.first_token_p50 = percentile(first_tokens, 50)
    metrics.first_token_p95 = percentile(first_tokens, 95)
    metrics.elapsed_p50 = percentile(elapsed, 50)
    metrics.elapsed_p95 = percentile(elapsed, 95)
    return metrics


def pct(numerator: int, denominator: int) -> str:
    if denominator <= 0:
        return "N/A"
    return f"{numerator / denominator * 100:.1f}% ({numerator}/{denominator})"


def _now_text() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")


def render_dry_run_report(items: list[dict[str, Any]], corpus: dict[str, str], grounded: int) -> str:
    answerable = sum(1 for item in items if item.get("answerable") is True)
    unanswerable = sum(1 for item in items if item.get("answerable") is False)
    corpus_lines = "\n".join(f"- `{name}`（{len(text)} 字符）" for name, text in corpus.items())
    return f"""# violet-rag 评测报告

> 生成时间：{_now_text()}
> 模式：**数据校验（dry-run）**

## 当前状态

| 项目 | 结果 |
|---|---|
| 数据集行数 | {len(items)}（可答 {answerable} / 不可答 {unanswerable}） |
| 字段与唯一性校验 | 通过 |
| 语料可溯源性（证据词命中语料） | {grounded}/{answerable} |
| 端到端评测（真实 LLM + 检索） | **未运行** |

语料：

{corpus_lines}

## 为什么没有指标数字

端到端评测需要同时具备：FastAPI 服务、PostgreSQL + pgvector、Redis，以及可用的
`CHAT_*` / `EMBED_*` 模型配置。当前环境没有 Docker 与真实 API Key，因此本报告只给出
数据校验结论，**不填写任何未经实跑的指标**。

## 生成真实指标

```powershell
# 1. 启动依赖与服务（安装 Docker Desktop 后）
docker compose up -d --build

# 2. 配置 .env 中的 CHAT_* 与 EMBED_*

# 3. 运行端到端评测（自动注册评测账号 -> 上传语料 -> 60 题 -> 写回本文件）
python -m eval.harness --base-url http://127.0.0.1:8000
```

指标口径见 `README.md`「评测」一节。
"""


def render_full_report(
    metrics: Metrics,
    records: list[dict[str, Any]],
    *,
    base_url: str,
    judge_status: str,
    corpus_names: list[str],
    duration_s: float,
) -> str:
    lines: list[str] = []
    lines.append("# violet-rag 评测报告")
    lines.append("")
    lines.append(f"> 生成时间：{_now_text()}")
    lines.append("> 模式：**端到端评测（真实 API + 真实 LLM）**")
    lines.append("")
    lines.append("## 配置")
    lines.append("")
    lines.append(f"- 服务地址：`{base_url}`")
    lines.append(f"- 语料：{', '.join(corpus_names)}")
    lines.append(
        f"- 题目数：{metrics.total}（可答 {metrics.answerable_total} / 不可答 {metrics.unanswerable_total}）"
    )
    lines.append(f"- LLM Judge：{judge_status}")
    lines.append(f"- 总耗时：{duration_s:.1f} 秒")
    lines.append("")
    lines.append("## 指标")
    lines.append("")
    lines.append("| 指标 | 结果 | 口径 |")
    lines.append("|---|---|---|")
    lines.append(
        f"| 引用证据命中率 | {pct(metrics.citation_hits, metrics.answerable_total)} | 可答题中，最终引用文本包含该题任一 evidence_term |"
    )
    if metrics.judge_ran:
        judged = metrics.judge_correct + metrics.judge_partial + metrics.judge_incorrect
        lines.append(
            f"| 答案正确率（Judge correct） | {pct(metrics.judge_correct, judged)} | 可答题中裁判判 correct 的比例 |"
        )
        lines.append(f"| 部分正确（Judge partial） | {pct(metrics.judge_partial, judged)} | 裁判判 partial |")
        lines.append(f"| 错误（Judge incorrect） | {pct(metrics.judge_incorrect, judged)} | 裁判判 incorrect |")
    else:
        lines.append("| 答案正确率（Judge） | 未评测 | 未配置裁判模型 |")
    lines.append(
        f"| 拒答准确率（不可答题） | {pct(metrics.refusals_on_unanswerable, metrics.unanswerable_total)} | 不可答题被判定为拒答的比例 |"
    )
    lines.append(
        f"| 误拒答率（可答题） | {pct(metrics.false_refusals, metrics.answerable_total)} | 可答题被判定为拒答的比例 |"
    )
    lines.append(f"| 请求错误数 | {metrics.errors}/{metrics.total} | SSE error 事件或 HTTP 失败 |")
    lines.append(f"| 平均引用数（可答） | {metrics.avg_citations:.2f} | 每道可答题最终 citations 数量 |")
    lines.append(f"| 平均 Agent 工具步数（可答） | {metrics.avg_steps:.2f} | `/api/chat/stream` done.steps |")
    lines.append(
        f"| 首字延迟 P50 / P95 | {metrics.first_token_p50 if metrics.first_token_p50 is not None else 'N/A'} ms / {metrics.first_token_p95 if metrics.first_token_p95 is not None else 'N/A'} ms | 从发起请求到首个 token |"
    )
    lines.append(
        f"| 端到端延迟 P50 / P95 | {metrics.elapsed_p50 if metrics.elapsed_p50 is not None else 'N/A'} ms / {metrics.elapsed_p95 if metrics.elapsed_p95 is not None else 'N/A'} ms | 服务器 done.elapsed_ms |"
    )
    lines.append("")
    lines.append("## 需要关注的样例")
    lines.append("")
    bad = [
        r
        for r in records
        if r.get("error")
        or (r["answerable"] and not r.get("citation_hit"))
        or (r["answerable"] and (r.get("judge") or {}).get("verdict") in {"partial", "incorrect"})
        or (not r["answerable"] and not r.get("refusal"))
    ]
    if not bad:
        lines.append("无。")
    else:
        lines.append("| id | 可答 | 引用命中 | 拒答 | Judge | 问题 | 备注 |")
        lines.append("|---|---|---|---|---|---|---|")
        for record in bad[:30]:
            judge = record.get("judge") or {}
            note = record.get("error") or judge.get("reason") or ""
            lines.append(
                f"| {record['id']} | {'是' if record['answerable'] else '否'} | "
                f"{'✓' if record.get('citation_hit') else '✗'} | {'✓' if record.get('refusal') else '✗'} | "
                f"{judge.get('verdict') or '-'} | {record['question']} | {str(note)[:60]} |"
            )
        if len(bad) > 30:
            lines.append(f"\n（仅展示前 30 条，共 {len(bad)} 条；完整明细见 `eval/reports/latest.jsonl`）")
    lines.append("")
    lines.append("## 说明")
    lines.append("")
    lines.append("- 拒答判定为关键词启发式（检测“无法确认 / 未提及 / 未找到”等拒答话术，不限制回答长度），仅作参考，不等同于人工审核。")
    lines.append("- Judge 使用 `CHAT_MODEL` 自身评审，存在同源偏差；写简历时建议同时标注口径。")
    lines.append("- 所有数字均来自本次实跑，明细逐题保存在 `eval/reports/latest.jsonl`。")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


def run_dry_run(args: argparse.Namespace) -> int:
    items = load_dataset(Path(args.dataset))
    corpus = load_corpus(Path(args.corpus_dir))
    errors, grounded = validate_dataset(items, corpus)

    answerable = sum(1 for item in items if item.get("answerable") is True)
    unanswerable = sum(1 for item in items if item.get("answerable") is False)
    print(f"[eval] 数据集：{args.dataset}")
    print(f"[eval] 题目总数：{len(items)}（可答 {answerable} / 不可答 {unanswerable}）")
    print(f"[eval] 语料：{', '.join(f'{k}({len(v)} 字符)' for k, v in corpus.items())}")
    print(f"[eval] 证据词可溯源：{grounded}/{answerable}")

    if errors:
        print(f"[eval] 校验失败（{len(errors)} 项）：", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1

    print("[eval] dry-run 通过：未调用 LLM、未连接数据库或服务")
    if args.report:
        report_path = Path(args.report)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(render_dry_run_report(items, corpus, grounded), encoding="utf-8")
        print(f"[eval] 已写入报告：{report_path}")
    return 0


def run_full(args: argparse.Namespace) -> int:
    items = load_dataset(Path(args.dataset))
    corpus = load_corpus(Path(args.corpus_dir))
    errors, grounded = validate_dataset(items, corpus)
    if errors:
        print(f"[eval] 评测集校验失败（{len(errors)} 项）：", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1
    print(f"[eval] 数据集校验通过：{len(items)} 题，证据词可溯源 {grounded} 题")

    load_env_file(ENV_PATH)
    base_url = args.base_url.rstrip("/")

    judge_model = None
    judge_status = "未启用（--no-judge）"
    if not args.no_judge:
        try:
            from eval.judge import JudgeUnavailable, build_judge_model

            judge_model = build_judge_model()
            judge_status = f"已启用（{os.getenv('CHAT_MODEL', '')}）"
        except JudgeUnavailable as exc:
            judge_status = f"未评测（{exc}）"
            print(f"[eval] 警告：{exc}；答案正确率将标记为未评测")
        except Exception as exc:  # noqa: BLE001 - 明确打印原因，不静默
            judge_status = f"未评测（初始化失败：{exc}）"
            print(f"[eval] 警告：Judge 初始化失败：{exc}")

    print(f"[eval] 登录评测账号 {args.email} @ {base_url}")
    try:
        token = login_or_register(base_url, args.email, args.password)
    except EvalHttpError as exc:
        print(f"[eval] 登录/注册失败：{exc}", file=sys.stderr)
        if exc.status == 0:
            print("[eval] 提示：请确认已执行 docker compose up -d 并启动了 FastAPI 服务。", file=sys.stderr)
        return 1

    corpus_files = sorted(
        path
        for path in Path(args.corpus_dir).iterdir()
        if path.suffix.lower() in {".md", ".markdown", ".txt", ".pdf"}
    )
    print(f"[eval] 上传语料：{', '.join(path.name for path in corpus_files)}")
    document_ids: list[int] = []
    try:
        for path in corpus_files:
            document = upload_document(base_url, token, path)
            document_ids.append(int(document["id"]))
            print(f"  - {path.name} -> document_id={document['id']} status={document.get('status')}")
        print("[eval] 等待后台解析、切块与向量化完成…")
        docs = wait_documents_ready(base_url, token, document_ids, timeout=args.upload_timeout)
        for doc in docs.values():
            print(f"  - {doc.get('filename')} ready，chunks={doc.get('chunk_count')}")
    except (EvalHttpError, RuntimeError) as exc:
        print(f"[eval] 文档准备失败：{exc}", file=sys.stderr)
        return 1

    subset = items[: args.limit] if args.limit and args.limit > 0 else items
    print(f"[eval] 开始逐题评测：{len(subset)} 题")
    records: list[dict[str, Any]] = []
    started = time.perf_counter()

    for index, item in enumerate(subset, start=1):
        question = str(item["question"])
        try:
            response = stream_question(base_url, token, question, document_ids, timeout=args.request_timeout)
            error = response.get("error")
            answer = str(response.get("answer") or "")
            citations = response.get("citations") or []
            refusal = is_refusal(answer)
            hit = (
                citation_hit(citations, list(item.get("evidence_terms") or []))
                if item["answerable"]
                else None
            )
            judge_verdict = None
            if judge_model is not None and item["answerable"] and not error:
                from eval.judge import judge_answer

                verdict = judge_answer(judge_model, question, str(item["reference"]), answer)
                judge_verdict = {"verdict": verdict.verdict, "reason": verdict.reason}
            record = {
                "id": item["id"],
                "question": question,
                "answerable": bool(item["answerable"]),
                "answer": answer,
                "citations": [
                    {
                        "chunk_id": c.get("chunk_id"),
                        "filename": c.get("filename"),
                        "snippet": c.get("snippet") or "",
                    }
                    for c in citations
                ],
                "citation_hit": hit,
                "refusal": refusal,
                "steps": response.get("steps", 0),
                "trace_count": response.get("trace_count", 0),
                "first_token_ms": response.get("first_token_ms"),
                "elapsed_ms": response.get("elapsed_ms"),
                "error": error,
                "judge": judge_verdict,
            }
        except EvalHttpError as exc:
            record = {
                "id": item["id"],
                "question": question,
                "answerable": bool(item["answerable"]),
                "answer": "",
                "citations": [],
                "citation_hit": False if item["answerable"] else None,
                "refusal": False,
                "steps": 0,
                "trace_count": 0,
                "first_token_ms": None,
                "elapsed_ms": None,
                "error": {"code": f"http_{exc.status}", "message": exc.detail},
                "judge": None,
            }
        records.append(record)
        status_bits = [
            "err" if record["error"] else "ok",
            "拒答" if record["refusal"] else "回答",
            f"hit={'Y' if record['citation_hit'] else 'N'}" if item["answerable"] else "-",
        ]
        if record["judge"]:
            status_bits.append(record["judge"]["verdict"])
        print(f"  [{index:02d}/{len(subset)}] {item['id']} {question[:26]}… {' '.join(status_bits)}")

    duration = time.perf_counter() - started
    metrics = compute_metrics(records)

    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        render_full_report(
            metrics,
            records,
            base_url=base_url,
            judge_status=judge_status,
            corpus_names=[path.name for path in corpus_files],
            duration_s=duration,
        ),
        encoding="utf-8",
    )
    details_path = Path(args.details)
    details_path.write_text(
        "\n".join(json.dumps(record, ensure_ascii=False) for record in records) + "\n",
        encoding="utf-8",
    )

    print("[eval] ===== 汇总 =====")
    print(f"[eval] 引用证据命中率：{pct(metrics.citation_hits, metrics.answerable_total)}")
    if metrics.judge_ran:
        judged = metrics.judge_correct + metrics.judge_partial + metrics.judge_incorrect
        print(f"[eval] Judge 正确率：{pct(metrics.judge_correct, judged)}")
    else:
        print(f"[eval] Judge 正确率：未评测（{judge_status}）")
    print(f"[eval] 不可答题拒答准确率：{pct(metrics.refusals_on_unanswerable, metrics.unanswerable_total)}")
    print(f"[eval] 可答题误拒答率：{pct(metrics.false_refusals, metrics.answerable_total)}")
    print(f"[eval] 请求错误数：{metrics.errors}/{metrics.total}")
    print(f"[eval] 报告：{report_path}")
    print(f"[eval] 明细：{details_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="violet-rag 评测脚本")
    parser.add_argument("--dry-run", action="store_true", help="只校验评测集与语料，不连接服务")
    parser.add_argument("--dataset", default=str(DATASET_PATH))
    parser.add_argument("--corpus-dir", default=str(CORPUS_DIR))
    parser.add_argument("--report", default="", help="报告输出路径（默认 eval/reports/latest.md）")
    parser.add_argument("--details", default=str(DETAILS_PATH))
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--email", default="eval-bot@example.com")
    parser.add_argument("--password", default="eval-password-123")
    parser.add_argument("--limit", type=int, default=0, help="只跑前 N 题（冒烟用，报告会注明）")
    parser.add_argument("--no-judge", action="store_true", help="不调用 LLM Judge（正确率标记为未评测）")
    parser.add_argument("--upload-timeout", type=float, default=300.0)
    parser.add_argument("--request-timeout", type=float, default=180.0)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.dry_run:
        return run_dry_run(args)
    if not args.report:
        args.report = str(REPORT_PATH)
    try:
        return run_full(args)
    except DatasetError as exc:
        print(f"[eval] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
