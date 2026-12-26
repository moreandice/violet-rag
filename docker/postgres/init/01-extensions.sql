-- 仅在数据卷首次创建时执行（pgvector 镜像已内置扩展，这里只负责「启用」）
CREATE EXTENSION IF NOT EXISTS vector;
-- 中文全文检索的候选方案之一（第 2 周定稿：pg_trgm / zhparser / bigram）
CREATE EXTENSION IF NOT EXISTS pg_trgm;