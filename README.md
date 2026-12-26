# violet-rag

Agentic RAG 文档问答 Agent：上传文档 → LLM 自主决定「查不查 / 查什么 / 够不够 / 要不要重试」→ 带可回溯引用的流式回答 → 60 题评测集一键评测。

项目定位是 **Agent 全栈作品**：核心在 LangChain + LangGraph 的 Agent 循环，同时具备完整的 FastAPI 后端、Vue 3 四页面、评测体系和 Docker Compose 部署文件。

> 当前状态（2026-12-26）：**已完成真实环境验收**。Docker Compose 四容器全部 healthy；PostgreSQL 17 + pgvector 建表、HNSW 检索与后台文档解析实跑通过；真实百炼模型（qwen-plus + text-embedding-v4）60 题全量评测请求错误 0/60、引用证据命中 40/40、Judge 38 correct + 2 partial、不可答题拒答 20/20（关键词启发式口径）。浏览器级 Playwright E2E 尚未补；未做公网部署。具体见「验收状态」。

## 架构

```mermaid
flowchart LR
    U[Vue 3 前端<br/>登录 / 文档库 / 上传 / 问答] -->|REST + SSE| N[Nginx 或 Vite 代理]
    N --> A[FastAPI]
    A --> DB[(PostgreSQL 17<br/>pgvector)]
    A --> R[(Redis<br/>会话缓存 + 上传锁)]
    A --> FS[(本地卷<br/>上传原文件)]
    A --> LG[LangGraph StateGraph<br/>agent ↔ tools]
    LG --> LC[LangChain ChatOpenAI<br/>bind_tools / Function Calling]
    LG --> RET[PgVectorRetriever<br/>按用户与文档隔离]
    RET --> DB
    EV[eval/harness.py] -->|注册 / 上传 / 流式问答| A
    EV --> J[LLM Judge]
```

一次问答的链路：

1. 前端通过 `POST /api/chat/stream` 发送问题、会话 ID 与可选文档范围。
2. `StateGraph` 在 `agent` 与 `tools` 两个节点间循环；模型通过 Function Calling 自主调用 `search_kb` / `read_chunk`。
3. 每一步工具调用产生 trace；最多 `AGENT_MAX_STEPS` 轮，达到上限后强制模型基于已有证据收口。
4. 回答中的 `[chunk:ID]` 标记由后端按本轮 evidence 校验，只保留真实检索到的 chunk。
5. 后端用 SSE 依次发送 `meta`、`token`、`trace`、`citations`、`done`；前端渲染 token、Agent 轨迹和可点击引用。
6. 消息、引用和工具步骤写入 PostgreSQL；最近上下文写入 Redis，Redis 故障时自动回退数据库历史。

## 技术栈

| 层 | 选型 | 说明 |
|---|---|---|
| 后端 | Python 3.11+、FastAPI、SQLAlchemy 2.x async、asyncpg、pydantic-settings | 异步 API；JWT + Argon2；结构化 JSON 日志；`X-Request-ID` 贯穿请求 |
| Agent | LangChain（`ChatOpenAI`、`bind_tools`、`@tool`）+ LangGraph `StateGraph` | 显式状态机，不依赖黑盒 Agent；可控步数、evidence 聚合、逐步 trace |
| 检索 | PostgreSQL 17 + pgvector | 余弦距离 top-k；所有查询强制带 `user_id`；HNSW 索引 |
| 缓存 | Redis 7 | 会话最近上下文缓存；上传幂等锁；不可用时降级，不阻断主链路 |
| 文档处理 | pypdf、LangChain Text Splitters | PDF 保留页码；TXT / MD 支持 UTF-8 与 GB18030；中文友好切分 |
| 流式 | SSE（`text/event-stream`） | 前端用 Fetch + ReadableStream 手解协议，支持中止生成 |
| 前端 | Vue 3 + Vite + TypeScript + Vue Router + Pinia + Element Plus | 四个页面：登录/注册、文档库、上传管理、聊天；引用原文弹层 + Agent 轨迹 |
| 评测 | 标准库 harness + LLM Judge | 60 题（40 可答 / 20 不可答）；可复现报告与逐题 JSONL |
| 部署 | Dockerfile、Docker Compose、Nginx | `db` / `redis` / `app` / `web` 四服务；Nginx 对 SSE 关闭缓冲 |

## 核心设计

### Agent：可控的 LangGraph 循环

- 工具只有两个：`search_kb(query, top_k)` 和 `read_chunk(chunk_id)`。
- `AgentState` 显式保存 `messages`、`steps`、`max_steps`、`evidence`、`tool_traces`。
- `agent` 节点绑定工具；`tools` 节点并发/顺序执行本轮 tool calls，并把异常转成可观察结果，让模型决定重试或拒答。
- 步数达到上限后，图会切换到**不带工具**的模型调用，并追加「禁止再调用工具」的收口提示，避免无限循环。
- 流式输出通过 LangGraph `astream(stream_mode=["messages", "values"])` 同时拿到 token、工具 trace 和最终 state。

### 引用可信度

- 提示词要求每个事实性结论标注 `[chunk:ID]`。
- 后端不会直接信任模型输出的编号：`build_citations()` 只保留**本轮工具 evidence 中确实存在**的 chunk。
- 前端对 `[chunk:ID]` 做分段渲染；命中 evidence 的引用可以点击查看文件名、页码、相似度和原文，未命中的编号会明确显示为无效引用。

### 上传与幂等

- 文件先校验扩展名（PDF / MD / TXT）、空文件、大小限制与内容。
- 以 `SHA-256` 作为同用户文档唯一键：相同内容重复上传返回原文档，不重复解析。
- Redis 锁覆盖并发上传的竞态窗口，数据库唯一约束兜底；Redis 不可用时仍可工作。
- 后台任务将文档从 `pending → processing → ready/failed`，失败原因写入 `documents.error`。

### SSE 与前端

- 后端流式事件：`meta`、`token`、`trace`、`citations`、`done`、`error`。
- 前端 `streamChat()` 手写缓冲区解析 `event:` / `data:` 帧，不额外依赖 EventSource（因为需要 POST + Authorization）。
- 支持停止生成（`AbortController`）；页面展示会话列表、文档筛选、工具调用轨迹、引用原文。
- Nginx 对 `/api/chat/stream` 单独关闭 `proxy_buffering` 和缓存，避免 token 被攒住一次性发送。

### 日志与错误

- 每个请求生成或透传 `X-Request-ID`，中间件记录方法、路径、状态码、耗时。
- 日志采用一行一个 JSON，便于检索 `request_id`。
- 模型配置缺失时，聊天接口返回结构化 `error` 事件（`configuration_error`）而不是伪造回答。
## 目录结构

```text
violet-rag/
├── backend/
│   ├── app/
│   │   ├── agents/            # LangChain/LangGraph：graph / prompts / state / tools / runtime
│   │   ├── api/               # auth / documents / conversations / chat / health
│   │   ├── core/              # 配置、JWT/Argon2、日志、中间件
│   │   ├── db/                # async engine、会话、建表与 pgvector 编解码
│   │   ├── models/            # users / documents / chunks / conversations / messages / agent_steps
│   │   ├── schemas/           # Pydantic 请求与响应
│   │   ├── services/          # 文档解析切块、embedding、pgvector 检索、Redis、SSE
│   │   └── main.py
│   ├── tests/                 # 30 个离线测试（含 pgvector 绑定与长拒答回归）
│   └── pyproject.toml
├── frontend/
│   ├── src/
│   │   ├── api/               # fetch 封装、SSE 解析、类型定义
│   │   ├── components/        # ChatMessage / CitationBadge / AgentTracePanel / DocumentTable / UploadDropzone
│   │   ├── router/            # Vue Router，history 模式 + 登录守卫
│   │   ├── stores/            # Pinia auth store
│   │   └── views/             # LoginView / DocumentsView / UploadView / ChatView
│   ├── package.json
│   ├── pnpm-lock.yaml
│   └── vite.config.ts
├── eval/
│   ├── corpus/                # 员工手册.md、IT安全规范.md
│   ├── dataset/qa.jsonl       # 60 题（40 可答 + 20 不可答）
│   ├── harness.py             # dry-run / 端到端评测 / 报告生成
│   ├── judge.py               # 独立裁判提示词与 JSON 解析
│   └── reports/latest.md      # 2026-12-26 真实 60 题端到端评测报告
├── docker/
│   ├── backend/Dockerfile
│   ├── frontend/Dockerfile
│   ├── nginx/default.conf
│   └── postgres/init/01-extensions.sql
├── docs/00-上下文与决策.md
├── scripts/verify.ps1         # Windows 一键本地验收
├── Makefile                   # 常用命令（需环境有 GNU make）
├── docker-compose.yml         # db + redis + app + web
└── .env.example
```

## 快速开始

### 方式 A：先做本地验收（当前机器可立即执行）

已安装依赖时，一条命令跑完：Python 编译检查 → 后端测试 → 评测集 dry-run → 前端类型检查 → 前端生产构建。

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\verify.ps1
```

如果虚拟环境不在 `.venv`，显式传入 Python：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\verify.ps1 -Python "C:\path\to\python.exe"
```

只跑后端检查：`powershell -ExecutionPolicy Bypass -File .\scripts\verify.ps1 -SkipFrontend`。

### 方式 B：Docker Compose 全栈启动（推荐用于真实问答）

前置：Docker Desktop + WSL2 已启动。

```powershell
# 1. 准备环境变量
Copy-Item .env.example .env

# 2. 编辑 .env，至少填写下面两组模型配置
#    CHAT_BASE_URL / CHAT_API_KEY / CHAT_MODEL
#    EMBED_BASE_URL / EMBED_API_KEY / EMBED_MODEL / EMBED_DIMENSION

# 3. 构建并启动 db / redis / app / web
docker compose up -d --build
docker compose ps

# 4. 访问
#    前端：  http://localhost:8080
#    API 文档：http://localhost:8000/docs
#    健康检查：http://localhost:8000/health
```

注意：

- `EMBED_DIMENSION` 必须与 embedding 模型实际输出维度一致（常见 1536 / 1024 / 768）。`chunks.embedding` 的表结构在首次建表时固定；**改维度后必须重建该表/数据卷**（例如 `docker compose down -v` 会清空本地数据）才能生效。
- 修改 `POSTGRES_*` 后若沿用旧数据卷，会导致应用账号与数据库不一致；开发环境可 `docker compose down -v` 重置。
- 对外部署前务必修改 `JWT_SECRET` 和数据库密码，不要把默认值直接暴露公网。
- 服务端口：`web` → `8080`、`app` → `8000`、`db` → `5432`、`redis` → `6379`。

### 方式 C：本地开发（后端与前端热更新）

```powershell
# 1. 只启动中间件（db + redis）
docker compose up -d db redis

# 2. 后端
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".\backend[dev]"
cd backend
uvicorn app.main:app --reload
# http://127.0.0.1:8000/health

# 3. 另开终端启动前端
cd frontend
pnpm install
pnpm dev
# http://localhost:5173；Vite 已代理 /api 与 /health 到 127.0.0.1:8000
```

前端默认不需要 `VITE_API_BASE`（同源 `/api` + Vite 代理 / Nginx 反代）。如果前端与后端不在同源部署，可在 `frontend/.env.local` 设置：

```dotenv
VITE_API_BASE=http://127.0.0.1:8000
```

## 常用命令

```powershell
# Windows 一键本地验收
powershell -ExecutionPolicy Bypass -File .\scripts\verify.ps1

# 分开跑
python -m pytest -c backend\pyproject.toml -q backend\tests
python -m eval.harness --dry-run
cd frontend; pnpm typecheck; pnpm build
cd frontend; pnpm dev

# Docker Compose
docker compose up -d --build      # 整套
docker compose up -d db redis     # 只起中间件
docker compose logs -f --tail=100 app web
docker compose down               # 停止（保留数据卷）
docker compose down -v            # 停止并清空数据卷（会删库）
```

仓库同时提供 `Makefile`（`make test`、`make typecheck`、`make build`、`make eval`、`make eval-full`、`make check`、`make up`、`make up-middleware`、`make down`、`make logs`），用于装有 GNU make 的环境；Windows 无 make 时直接使用上面的 PowerShell 命令即可。
## API 一览

除 `/health`、注册、登录外，其余接口需要 `Authorization: Bearer <token>`。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 服务健康检查 |
| POST | `/api/auth/register` | 注册并返回 JWT |
| POST | `/api/auth/login` | 登录并返回 JWT |
| GET | `/api/auth/me` | 当前用户 |
| GET | `/api/documents` | 当前用户的文档列表（含解析状态与 chunk 数） |
| POST | `/api/documents` | multipart 字段 `file`；按内容 SHA-256 幂等，返回 pending 文档并后台解析 |
| DELETE | `/api/documents/{id}` | 删除本人文档、chunk 与落盘文件 |
| GET | `/api/conversations` | 会话列表 |
| GET | `/api/conversations/{id}/messages` | 会话消息、引用与 Agent 步骤 |
| DELETE | `/api/conversations/{id}` | 删除本人会话与 Redis 历史 |
| POST | `/api/chat/stream` | SSE 流式问答 |

`POST /api/chat/stream` 请求体：

```json
{
  "question": "年假可以跨年使用吗？",
  "conversation_id": null,
  "document_ids": [1, 2]
}
```

SSE 事件顺序与含义：

| 事件 | 数据 | 时机 |
|---|---|---|
| `meta` | `conversation_id`、`user_message_id`、`model` | 消息落库后、Agent 开始前 |
| `token` | `text` | 模型逐 token 生成时 |
| `trace` | `trace`（`step_no` / `tool` / `args` / `elapsed_ms` / `result_digest` / `error`） | 每轮工具执行后 |
| `citations` | `citations[]`（chunk、文件、页码、score、snippet、text） | 回答完成并通过 evidence 校验后 |
| `done` | `conversation_id`、`message_id`、`steps`、`trace_count`、`citation_count`、`first_token_ms`、`elapsed_ms`、`answer` | 全部完成 |
| `error` | `code`、`message`、`request_id` | 配置错误或运行失败 |

## 评测

### 数据与口径

- 语料：`eval/corpus/员工手册.md`、`eval/corpus/IT安全规范.md`（自造，共约 2.6k 字符，7 章制度 + 7 章安全规范）。
- 评测集：`eval/dataset/qa.jsonl`，共 **60 题**：40 可答 + 20 不可答；每题包含 `id / question / answerable / reference / evidence_terms / source`。
- dry-run 会校验：行数与 40/20 桶、字段类型、ID 唯一、语料来源存在、可答题的每个 `evidence_terms` 至少有一个能在对应语料中找到。
- 完整评测会自动注册/登录评测账号、上传两份语料、等待向量化就绪，然后逐题调用真实 `/api/chat/stream`。

各项指标定义：

| 指标 | 口径 |
|---|---|
| 引用证据命中率 | 可答题中，返回引用的 `snippet/text` 至少命中该题一个 `evidence_terms` 的比例 |
| Judge 正确率 | 可答题由 LLM Judge 按 `correct / partial / incorrect` 判定的分布（必须配置 `CHAT_*`） |
| 不可答题拒答准确率 | 不可答题中出现拒答话术（如“无法确认 / 未提及 / 未找到”）的比例；关键词启发式，不限制回答长度，需结合逐题明细人工抽查 |
| 可答题误拒答率 | 可答题被同一拒答启发式判为拒答的比例 |
| 请求错误数 | HTTP 异常或 SSE `error` 事件数量 |
| 首字延迟 P50 / P95 | 请求发起到首个 token 的毫秒数（优先用服务端 `done.first_token_ms`，缺失时用客户端观测） |
| 端到端延迟 P50 / P95 | 服务端 `done.elapsed_ms` 的 P50 / P95 |

### 运行方式

```powershell
# 仅校验数据集（离线，不连服务，不需要 Key）
python -m eval.harness --dry-run

# 完整评测：先确保服务已启动且 .env 中 CHAT_* / EMBED_* 可用
python -m eval.harness --base-url http://127.0.0.1:8000

# 只跑前 5 题做冒烟；不调用 Judge（只统计引用/拒答/延迟）
python -m eval.harness --base-url http://127.0.0.1:8000 --limit 5 --no-judge
```

输出：

- 汇总报告：`eval/reports/latest.md`
- 逐题明细：`eval/reports/latest.jsonl`（已 gitignore，不入库）

当前仓库中的 `eval/reports/latest.md` 是 **2026-12-26 真实端到端评测报告**（qwen-plus + text-embedding-v4，60 题，总耗时 255.9 秒）：引用证据命中 **40/40（100%）**；Judge **38 correct + 2 partial**（正确率 95%，incorrect 0）；不可答题拒答 **20/20（100%，关键词启发式）**；可答题误拒答 **0/40**；请求错误 **0/60**；首字延迟 P50 **437 ms** / P95 856 ms；端到端延迟 P50 3057 ms / P95 6475 ms；平均 Agent 工具步数 1.00。

评测局限（写简历/面试时必须如实说明）：

- 语料和题目规模小，适合展示评测方法，不等同于生产基准。
- Judge 默认使用 `CHAT_MODEL` 本身，存在同源偏差；更严谨的做法是换独立裁判模型并做人工抽查。
- 拒答识别是关键词启发式（已去掉 160 字长度限制，但仍属启发式）；语义级拒答建议人工抽查或用独立 Judge 复核。
- 每个问题在评测中新建会话，主要衡量单轮问答；多轮追问需要另加测试集。

## 部署说明

`docker-compose.yml` 定义四个服务：

| 服务 | 镜像/构建 | 端口 | 说明 |
|---|---|---|---|
| `db` | `pgvector/pgvector:pg17` | `5432` | 初始化脚本启用 `vector` 与 `pg_trgm` |
| `redis` | `redis:7-alpine` | `6379` | AOF 持久化；应用故障时自动降级 |
| `app` | `docker/backend/Dockerfile` | `8000` | 非 root 用户；`/health` 健康检查；上传文件落 `appdata` 卷 |
| `web` | `docker/frontend/Dockerfile` | `8080 → 80` | 多阶段构建，Nginx 托管静态资源并反代 `/api`、`/health` |

Nginx 关键配置：`/api/chat/stream` 关闭 `proxy_buffering` / `proxy_cache`、延长读写超时；`try_files ... /index.html` 支持 Vue Router history 模式。

## 验收状态（2026-12-26 真实环境）

| 检查项 | 结果 | 说明 |
|---|---|---|
| Python 语法检查 `compileall` | 通过 | `backend/app`、`eval` 无语法错误 |
| 后端离线测试 `pytest` | **30 passed** | 覆盖安全/JWT、健康检查、切块、SSE/引用、Agent 图（search/read/max steps/stream）、评测数据与 Judge 解析、pgvector 绑定护栏、长拒答识别 |
| 前端类型检查 `pnpm typecheck` | 通过 | `vue-tsc --noEmit` |
| 前端生产构建 `pnpm build` | 通过 | 1660 modules transformed；产物在 `frontend/dist`（不提交） |
| Docker Compose 真实启动 | **4/4 healthy** | Docker Desktop 29.10.2 + Compose v5.8.1；`db / redis / app / web` 全部 healthy |
| 数据库与扩展 | 通过 | PostgreSQL 17 + pgvector：`vector` / `pg_trgm` 已启用；6 张表；`chunks.embedding = vector(1024)`；HNSW 索引存在 |
| 健康检查与前端入口 | 通过 | `GET /health` 返回 200；`http://127.0.0.1:8080/` 返回 200；Nginx 反代 `/health` 与 `/api/` 正常 |
| 真实 LLM 端到端评测 | **通过** | 2026-12-26，qwen-plus + text-embedding-v4，60 题全量耗时 255.9 秒，请求错误 **0/60** |
| 评测指标 | 实测 | 引用证据命中 **40/40（100%）**；Judge **38 correct + 2 partial**（正确率 95%，incorrect 0）；不可答拒答 **20/20（100%，关键词启发式）**；可答误拒答 **0/40**；首字延迟 P50 **437 ms** / P95 856 ms；端到端 P50 3057 ms / P95 6475 ms；平均 Agent 工具步数 1.00 |
| 浏览器级 Playwright E2E | **未运行** | 已完成 HTTP/API 级真实联调与评测；未做浏览器自动化截图/录屏 |

结论：代码、单测、前端构建、Docker 四容器、真实数据库/向量检索、真实百炼模型 E2E 与 60 题评测均已实跑通过。尚未做公网部署，不能声称「已上线」；浏览器级 E2E 仍是后续项。

## 真实联调修复记录

- **pgvector 绑定冲突**：`pgvector.sqlalchemy.Vector` 会把向量序列化为文本，而 `register_vector` 的 asyncpg codec 只接受 list/ndarray，导致检索 SQL 报 `expected list or ndarray`。已移除 codec 注册（二者只能选其一），并加 `backend/tests/test_db_vector_binding.py` 回归护栏。
- **拒答统计误判**：原 harness 要求拒答回答不超过 160 字，导致模型「先复述检索结果、再明确无法确认」的详细拒答被记为未拒答（首轮误报 35%）。已改为不限制长度的关键词判定并补测试；修正后不可答题拒答 20/20。
- **国内网络构建**：Dockerfile 已配置 pip 阿里云源与 npm npmmirror；镜像可用 AWS ECR Public 同 digest 源拉取。

## 已知限制

- pgvector 绑定约定：使用 SQLAlchemy `Vector` 时不要注册 asyncpg vector codec；`backend/tests/test_db_vector_binding.py` 已守护该约束。
- 文档后台任务使用 FastAPI `BackgroundTasks`：进程重启时处于 `pending/processing` 的任务不会自动恢复，也没有独立重试队列；生产化可换 Celery/ARQ。
- 表结构由 `Base.metadata.create_all` 创建，没有 Alembic 迁移；`EMBED_DIMENSION` 变更需要重建 `chunks`。
- 检索为纯向量 top-k，没有混合检索、rerank；PDF 仅支持可提取文本，扫描件需要 OCR。
- 评测的拒答判断是关键词启发式，Judge 与问答默认同模型，存在同源偏差；当前数据集只有 60 题、单轮问答。
- 前端构建有 chunk > 500 kB 警告，来自 Element Plus 全量引入；不影响功能，后续可改为按需引入。
- 没有限流、配额、多租户/RBAC、对象存储；本地演示可以，公网生产部署前应补齐。
- 前端已通过类型检查与生产构建并随 Nginx 容器提供服务；尚未做浏览器级 Playwright E2E。

## 后续可选增强（不影响当前可演示性）

1. 浏览器级 Playwright E2E：覆盖注册/登录、上传、流式问答、引用弹层与停止生成。
2. 演示素材：截取四个页面与评测报告，录 1–2 分钟 demo；公网部署前更换 `JWT_SECRET`、数据库密码并配置 HTTPS。
3. 评测增强：换独立裁判模型复核 Judge；扩充多轮、多文档、跨文档冲突与权限隔离测试。
4. 生产化：Alembic 迁移、Celery/ARQ 异步任务、限流/配额、混合检索 + rerank、对象存储。

## 简历写法（按 2026-12-26 实测）

- 独立完成 **Agentic RAG 文档问答 Agent** 全栈项目：FastAPI + PostgreSQL/pgvector + Redis + **LangChain / LangGraph（StateGraph + bind_tools Function Calling）** + SSE + Vue 3 四页面 + Docker Compose/Nginx；实现 JWT 鉴权、文档 SHA-256 幂等、异步解析切块、引用回溯与逐步 trace。
- 让模型自主决定是否检索、改写重查与拒答；后端只保留本轮 evidence 中真实存在的 `[chunk:ID]` 引用。自建 60 题（40 可答 / 20 不可答）评测集，一键生成报告：真实端到端实测引用证据命中率 100%（40/40）、Judge 38/40 correct + 2 partial（同源 qwen-plus 自评）、不可答题拒答 20/20（关键词启发式口径）、请求错误 0/60、首字延迟 P50 437 ms。
- 工程化：Redis 会话缓存与上传锁（故障自动降级）、`request_id` JSON 结构化日志、Nginx 针对 SSE 关闭缓冲、Docker 多服务健康检查与前端多阶段构建。

面试时重点讲清：为什么用 LangGraph 显式状态机而不是黑盒 Agent、步数上限与强制收口、引用校验如何防伪、Redis 缓存一致性与降级、评测集如何避免自欺、SSE 经过 Nginx 为什么会卡以及如何排查。

更多决策背景见 [docs/00-上下文与决策.md](docs/00-上下文与决策.md)。