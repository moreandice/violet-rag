# violet-rag

多租户文档知识库问答服务：注册登录 → 上传文档 → 异步解析入库 → 混合检索 → 带引用的流式回答 → 评测看板。

> 状态：第 1 周（骨架搭建中）。当前仓库只有一个可运行的空壳：`/health` + 三个中间件的 compose 编排，
> 业务功能逐一补上后这里会同步更新。

## 技术栈

| 层 | 选型 |
|---|---|
| 后端 | FastAPI（Python 3.11+） |
| 前端 | Vue3 + Vite + Element Plus（待建） |
| 元数据 / 向量 | PostgreSQL + pgvector |
| 缓存 / 限流 | Redis |
| 异步队列 | ARQ（第 2 周接入） |
| 文件存储 | MinIO |
| 流式 | SSE |
| 部署 | Docker Compose + Nginx（第 4 周） |

## 目录结构

```
violet-rag/
├── backend/                 # FastAPI 后端
│   ├── app/
│   │   ├── api/             # 路由（按资源分文件）
│   │   ├── core/            # 配置等基础设施
│   │   └── main.py          # 应用入口
│   ├── tests/
│   └── pyproject.toml
├── docker/postgres/init/    # PostgreSQL 首次启动的初始化 SQL
├── docs/                    # 设计文档与决策记录
├── docker-compose.yml       # 本地开发中间件：PostgreSQL / Redis / MinIO
└── .env.example             # 环境变量模板
```

## 本地开发

前置：Docker Desktop（WSL2 后端）已启动；Python 3.11+（开发机为 3.13）。

```powershell
# 1. 环境变量
Copy-Item .env.example .env

# 2. 起中间件（首次需要拉镜像）
docker compose up -d
docker compose ps          # db / redis / minio 三个都是 healthy

# 3. 建虚拟环境并安装后端（在仓库根目录）
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".\backend[dev]"

# 4. 启动 API
uvicorn app.main:app --reload
# 打开 http://127.0.0.1:8000/health ，或 http://127.0.0.1:8000/docs

# 5. 跑测试
pytest
```

- MinIO 控制台：http://127.0.0.1:9001 （账号密码见 `.env`，默认 `minioadmin / minioadmin`）
- 改端口或密码：只改 `.env`，`docker-compose.yml` 会自动读取