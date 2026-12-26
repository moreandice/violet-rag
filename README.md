# violet-rag

Agentic RAG 文档问答 Agent：上传文档 → LLM 自主决定「查不查 / 查什么 / 够不够 / 要不要重试」→ 带引用的流式回答 → 一键评测。

> 状态：骨架阶段（第 1 天）。目前只有 `/health` 和 PostgreSQL(pgvector) 的 compose 编排，业务功能按
> [docs/00-上下文与决策.md](docs/00-上下文与决策.md) 第 8 节的排期推进，完成一项更新一项。

## 技术栈

| 层 | 选型 |
|---|---|
| 后端 | FastAPI + SQLAlchemy 2.x (async) + asyncpg |
| 存储 | PostgreSQL 17 + pgvector |
| Agent | 自写 tool-calling 循环（OpenAI 兼容 function calling，不依赖 LangChain） |
| 流式 | SSE |
| 前端 | 单页静态页面（原生 HTML + JS，由 FastAPI 托管） |
| 部署 | Dockerfile + Docker Compose（app + db） |

## 目录结构

```
violet-rag/
├── backend/
│   ├── app/
│   │   ├── api/             # 路由（按资源分文件）
│   │   ├── core/            # 配置等基础设施
│   │   └── main.py          # 应用入口
│   ├── tests/
│   └── pyproject.toml
├── docker/postgres/init/    # PostgreSQL 首次启动的初始化 SQL（启用 vector 扩展）
├── docs/                    # 交接文档、决策记录
├── docker-compose.yml       # 本地开发：PostgreSQL + pgvector
└── .env.example             # 环境变量模板
```

## 本地开发

前置：Docker Desktop（WSL2 后端）已启动；Python 3.11+（开发机为 3.13）。

```powershell
# 1. 环境变量
Copy-Item .env.example .env      # 按需填 CHAT_* / EMBED_* 三组

# 2. 起数据库
docker compose up -d
docker compose ps                # violet-db 显示 healthy

# 3. 建虚拟环境并安装后端（在仓库根目录）
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".\backend[dev]"

# 4. 启动 API
uvicorn app.main:app --reload
# http://127.0.0.1:8000/health   http://127.0.0.1:8000/docs

# 5. 跑测试
pytest
```