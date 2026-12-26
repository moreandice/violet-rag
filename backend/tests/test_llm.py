"""LangChain 模型工厂测试：只构造客户端，不发网络请求。"""

import pytest
from langchain_openai import ChatOpenAI, OpenAIEmbeddings

from app.agents.llm import build_chat_model, build_embedding_model
from app.core.config import Settings


def _settings(**overrides: str) -> Settings:
    values = {
        "chat_base_url": "http://127.0.0.1:9999/v1",
        "chat_api_key": "sk-chat-test",
        "chat_model": "test-chat",
        "embed_base_url": "http://127.0.0.1:9999/v1",
        "embed_api_key": "sk-embed-test",
        "embed_model": "test-embed",
    }
    values.update(overrides)
    return Settings(**values)


def test_build_chat_and_embedding_models() -> None:
    cfg = _settings()

    chat = build_chat_model(cfg)
    embeddings = build_embedding_model(cfg)

    assert isinstance(chat, ChatOpenAI)
    assert isinstance(embeddings, OpenAIEmbeddings)
    assert chat.model_name == "test-chat"
    assert chat.openai_api_base == "http://127.0.0.1:9999/v1"
    assert embeddings.model == "test-embed"
    assert embeddings.openai_api_base == "http://127.0.0.1:9999/v1"
    # 兼容端点只接受字符串 input，不能走 tiktoken token id 分支
    assert embeddings.check_embedding_ctx_length is False


def test_missing_chat_config_has_actionable_error() -> None:
    cfg = _settings(chat_base_url="", chat_api_key="", chat_model="")

    with pytest.raises(ValueError) as exc_info:
        build_chat_model(cfg)

    message = str(exc_info.value)
    assert "CHAT_BASE_URL" in message
    assert "CHAT_API_KEY" in message
    assert "CHAT_MODEL" in message