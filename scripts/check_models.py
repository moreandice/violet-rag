"""模型连通性自检：不启动 Docker / 数据库，只验证 .env 中的 CHAT_* 与 EMBED_* 是否可用。

用法（仓库根目录，先按 .env.example 填好 .env）：

    python scripts/check_models.py

依次验证三件事，全部 PASS 才说明模型侧配置正确：
1. Embedding 接口可调用，且返回维度 == EMBED_DIMENSION；
2. Chat 接口可调用（普通对话）；
3. Chat 接口支持 Function Calling（Agent 的 search_kb / read_chunk 依赖它）。
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from langchain_core.tools import tool  # noqa: E402

from app.agents.llm import build_chat_model, build_embedding_model  # noqa: E402
from app.core.config import Settings  # noqa: E402


def _mask(value: str) -> str:
    value = (value or "").strip()
    if len(value) <= 8:
        return "***"
    return f"{value[:4]}...{value[-4:]}"


def _explain(exc: Exception) -> str:
    status = getattr(exc, "status_code", None)
    text = " ".join(str(exc).split())
    hint = ""
    if status == 401:
        hint = "（API Key 无效，或 Key 与 BASE_URL 不属于同一平台）"
    elif status == 404:
        hint = "（BASE_URL 或 MODEL 写错：BASE_URL 一般要以 /v1 结尾，模型名需与平台文档完全一致）"
    elif status == 429:
        hint = "（限流或账户余额 / 免费额度不足）"
    elif status is None and any(
        word in text.lower() for word in ("timeout", "timed out", "connect", "getaddrinfo", "name or service")
    ):
        hint = "（网络不通：检查 BASE_URL 拼写；访问国内平台时不要开代理）"
    return f"{type(exc).__name__}: {text[:300]}{hint}"


def _check_preflight(cfg: Settings) -> bool:
    pairs = [
        ("CHAT_BASE_URL", cfg.chat_base_url),
        ("CHAT_API_KEY", cfg.chat_api_key),
        ("CHAT_MODEL", cfg.chat_model),
        ("EMBED_BASE_URL", cfg.embed_base_url),
        ("EMBED_API_KEY", cfg.embed_api_key),
        ("EMBED_MODEL", cfg.embed_model),
    ]
    print(f".env 路径: {REPO_ROOT / '.env'}  (存在: {(REPO_ROOT / '.env').exists()})")
    print(f"CHAT   : base_url={cfg.chat_base_url or '(空)'}  model={cfg.chat_model or '(空)'}  api_key={_mask(cfg.chat_api_key)}")
    print(f"EMBED  : base_url={cfg.embed_base_url or '(空)'}  model={cfg.embed_model or '(空)'}  api_key={_mask(cfg.embed_api_key)}  dimension={cfg.embed_dimension}")
    missing = [name for name, value in pairs if not (value or "").strip()]
    if missing:
        print(f"\nFAIL 缺少配置: {', '.join(missing)}；请先在仓库根目录 .env 中填写（参考 .env.example）")
        return False
    return True


async def _check_embedding(cfg: Settings) -> tuple[bool, str]:
    try:
        model = build_embedding_model(cfg)
        vector = await model.aembed_query("连接测试")
    except Exception as exc:  # noqa: BLE001
        return False, _explain(exc)
    dimension = len(vector)
    if dimension != cfg.embed_dimension:
        return False, (
            f"模型返回 {dimension} 维，但 EMBED_DIMENSION={cfg.embed_dimension}。"
            f"请把 .env 的 EMBED_DIMENSION 改成 {dimension}；"
            "若已经建过 chunks 表 / 数据卷，需要 docker compose down -v 后重建。"
        )
    return True, f"{cfg.embed_model} 返回 {dimension} 维，与 EMBED_DIMENSION 一致"


async def _check_chat(cfg: Settings) -> tuple[bool, str]:
    try:
        reply = await build_chat_model(cfg).ainvoke("只回复两个字：可用")
    except Exception as exc:  # noqa: BLE001
        return False, _explain(exc)
    text = reply.content if isinstance(reply.content, str) else str(reply.content)
    return True, f"模型回复: {text.strip()[:60]!r}"


@tool
def ping(text: str) -> str:
    """连通性测试工具：原样返回传入的 text。"""
    return f"pong:{text}"


async def _check_tool_calling(cfg: Settings) -> tuple[bool, str]:
    try:
        reply = await build_chat_model(cfg).bind_tools([ping]).ainvoke(
            "请调用 ping 工具，参数 text 填 ok。只调用工具，不要输出其他内容。"
        )
    except Exception as exc:  # noqa: BLE001
        return False, _explain(exc)
    calls = getattr(reply, "tool_calls", None) or []
    if not calls:
        return False, "模型只返回了文本、没有产生 tool_calls：该模型可能不支持 Function Calling，不能用于本项目的 Agent"
    first = calls[0]
    return True, f"产生 tool_call: name={first.get('name')} args={first.get('args')}"


async def main() -> int:
    cfg = Settings()
    if not _check_preflight(cfg):
        return 1

    checks = [
        ("Embedding 接口 + 维度", _check_embedding),
        ("Chat 接口", _check_chat),
        ("Chat Function Calling", _check_tool_calling),
    ]
    failed = 0
    print()
    for name, func in checks:
        ok, detail = await func(cfg)
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")
        if not ok:
            failed += 1
    print()
    if failed:
        print(f"共 {failed} 项未通过，请按上面的提示修改 .env 后重跑：python scripts/check_models.py")
        return 1
    print("全部通过：模型侧配置正确，可以继续 docker compose up -d --build。")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))