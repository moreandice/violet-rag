"""由环境配置创建 LangChain 的 Chat / Embedding 模型。"""

from langchain_openai import ChatOpenAI, OpenAIEmbeddings

from app.core.config import Settings, get_settings


def build_chat_model(settings: Settings | None = None) -> ChatOpenAI:
    cfg = settings or get_settings()
    _require(
        cfg.chat_base_url,
        cfg.chat_api_key,
        cfg.chat_model,
        names=("CHAT_BASE_URL", "CHAT_API_KEY", "CHAT_MODEL"),
    )
    return ChatOpenAI(
        model=cfg.chat_model,
        base_url=cfg.chat_base_url,
        api_key=cfg.chat_api_key,
        temperature=0.0,
    )


def build_embedding_model(settings: Settings | None = None) -> OpenAIEmbeddings:
    cfg = settings or get_settings()
    _require(
        cfg.embed_base_url,
        cfg.embed_api_key,
        cfg.embed_model,
        names=("EMBED_BASE_URL", "EMBED_API_KEY", "EMBED_MODEL"),
    )
    return OpenAIEmbeddings(
        model=cfg.embed_model,
        base_url=cfg.embed_base_url,
        api_key=cfg.embed_api_key,
        # 默认 True 会先用 tiktoken 分词并把 token id 数组作为 input 发送，
        # 只有 OpenAI 官方端点接受；百炼 / 硅基流动等兼容端点要求字符串 input。
        check_embedding_ctx_length=False,
    )


def _require(*values: str, names: tuple[str, ...]) -> None:
    missing = [name for name, value in zip(names, values, strict=True) if not (value or "").strip()]
    if missing:
        raise ValueError(f"缺少模型配置：{', '.join(missing)}；请先在仓库根目录 .env 中填写")