# violet-rag

Agentic RAG 文档问答 Agent：上传文档 → LLM 自主决定「查不查 / 查什么 / 够不够 / 要不要重试」→ 带引用的流式回答 → 一键评测。

> 状态：骨架阶段。已有 `/health`、PostgreSQL(pgvector) + Redis 的 compose 编排，以及
> **LangChain + LangGraph Agent 循环骨架**（`backend/app/agents/`，带 fake LLM 离线测试）；业务 API 与前端按
> [docs/00-上下文与决策.md](docs/00-上下文与决策.md) 第 8 节的排期推进。

## 技术栈

| 层 | 选型 |
|---|---|
| 后端 | FastAPI + SQLAlchemy 2.x (async) + asyncpg + pydantic-settings |
| 存储 | PostgreSQL 17 + pgvector；Redis（会话缓存 / 幂等锁） |
| Agent | LangChain（ChatOpenAI + bind_tools + @tool）+ LangGraph StateGraph 状态机编排 Agent 循环 |
| 流式 | SSE |
| 前端 | Vue3 + Vite + Vue Router + Pinia + Element Plus（四页面：登录 / 文档列表 / 上传管理 / 聊天） |
| 部署 | Dockerfile + Docker Compose（app + db + redis）+ Nginx |

## 目录结构

```
violet-rag/
├── backend/
│   ├── app/
│   │   ├── agents/          # LangChain/LangGraph Agent（StateGraph、tools、prompt、trace）
│   │   ├── api/             # 路由（按资源分文件）
│   │   ├── core/            # 配置等基础设施
│   │   └── main.py          # 应用入口
│   ├── tests/
│   └── pyproject.toml
├── docker/postgres/init/    # PostgreSQL 首次启动的初始化 SQL（启用 vector 扩展）
├── docs/                    # 交接文档、决策记录
├── docker-compose.yml       # 本地开发：PostgreSQL + pgvector、Redis
└── .env.example             # 环境变量模板
```

## 本地开发

前置：Docker Desktop（WSL2 后端）已启动；Python 3.11+（开发机为 3.13）；Node.js（前端阶段）。

```powershell
# 1. 环境变量
Copy-Item .env.example .env      # 按需填 CHAT_* / EMBED_* 三组

# 2. 起中间件
docker compose up -d
docker compose ps                # violet-db / violet-redis 都是 healthy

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