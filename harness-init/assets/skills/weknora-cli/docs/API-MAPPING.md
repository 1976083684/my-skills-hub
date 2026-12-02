# API 映射表：MCP 工具 → REST 端点 → CLI 命令

对照源码：`WeKnora/mcp-server/weknora_mcp_server.py`（v1.0.0 时点）。
所有路径均相对 `WEKNORA_BASE_URL`（默认 `https://brainhub.hmglog.com/api/v1`）。

## 租户 Tenant

| MCP 工具 | 方法 | 端点 | CLI 命令 |
| --- | --- | --- | --- |
| `create_tenant` | POST | `/tenants` | `tenant create` |
| `list_tenants` | GET | `/tenants` | `tenant list` |
| （client 有，MCP 未暴露） | GET | `/tenants/{tenant_id}` | `tenant get` |

## 知识库 Knowledge Base

| MCP 工具 | 方法 | 端点 | CLI 命令 |
| --- | --- | --- | --- |
| `create_knowledge_base` | POST | `/knowledge-bases` | `kb create` |
| `list_knowledge_bases` | GET | `/knowledge-bases` | `kb list` |
| `list_shared_knowledge_bases` | GET | `/shared-knowledge-bases` | `kb list --shared` |
| `get_knowledge_base` | GET | `/knowledge-bases/{kb_id}` | `kb get` |
| `delete_knowledge_base` | DELETE | `/knowledge-bases/{kb_id}` | `kb delete` |
| （client 有，MCP 未暴露） | PUT | `/knowledge-bases/{kb_id}` | `kb update` |

## 检索 Search

| MCP 工具 | 方法 | 端点 | CLI 命令 |
| --- | --- | --- | --- |
| `hybrid_search` | POST | `/knowledge-bases/{kb_id}/hybrid-search` | `search` |

请求体：`{"query_text", "vector_threshold", "keyword_threshold", "match_count"}`。
`kb_id` 支持名称自动解析（CLI 实现与 MCP 一致：UUID 直通，否则查自有库 + 共享库）。

## 知识条目 Knowledge

| MCP 工具 | 方法 | 端点 | CLI 命令 |
| --- | --- | --- | --- |
| `create_knowledge_from_text` | POST | `/knowledge-bases/{kb_id}/knowledge/manual` | `knowledge add-text` |
| `create_knowledge_from_file` | POST | `/knowledge-bases/{kb_id}/knowledge/file`（multipart） | `knowledge add-file` |
| `create_knowledge_from_url` | POST | `/knowledge-bases/{kb_id}/knowledge/url` | `knowledge add-url` |
| `update_knowledge_from_text` | PUT | `/knowledge/manual/{knowledge_id}` | `knowledge update` |
| `list_knowledge` | GET | `/knowledge-bases/{kb_id}/knowledge` | `knowledge list` |
| `get_knowledge` | GET | `/knowledge/{knowledge_id}` | `knowledge get` |
| `delete_knowledge` | DELETE | `/knowledge/{knowledge_id}` | `knowledge delete` |

## 分块 Chunk

| MCP 工具 | 方法 | 端点 | CLI 命令 |
| --- | --- | --- | --- |
| `list_chunks` | GET | `/chunks/{knowledge_id}` | `chunk list` |
| `delete_chunk` | DELETE | `/chunks/{knowledge_id}/{chunk_id}` | `chunk delete` |

## Wiki

| MCP 工具 | 方法 | 端点 | CLI 命令 |
| --- | --- | --- | --- |
| `wiki_search` | GET | `/knowledgebase/{kb_id}/wiki/search?q=&limit=` | `wiki search` |
| `wiki_index_view` | GET | `/knowledgebase/{kb_id}/wiki/index?limit=` | `wiki index` |
| `wiki_read_page` | GET | `/knowledgebase/{kb_id}/wiki/pages/{slug}` | `wiki read` |

> Wiki 端点使用 `knowledgebase`（无连字符），与其他资源不同。

## 会话与问答 Session / Chat

| MCP 工具 | 方法 | 端点 | CLI 命令 |
| --- | --- | --- | --- |
| `create_session` | POST | `/sessions` | `session create` |
| `get_session` | GET | `/sessions/{session_id}` | `session get` |
| `list_sessions` | GET | `/sessions` | `session list` |
| `delete_session` | DELETE | `/sessions/{session_id}` | `session delete` |
| `chat` | POST | `/knowledge-chat/{session_id}`（SSE） | `chat ask` |
| `agent_chat` | POST | `/agent-chat/{session_id}`（SSE） | `chat ask-agent` |

SSE 事件类型：`answer`（增量文本）、`references`（引用）、`error`、`complete`。
CLI 累积 `answer`、提取 `references`，返回 `{answer, references, session_id}`。

## Agent

| MCP 工具 | 方法 | 端点 | CLI 命令 |
| --- | --- | --- | --- |
| `list_agents` | GET | `/agents` | `agent list` |
| `get_agent` | GET | `/agents/{agent_id}` | `agent get` |

## 模型 Model

| MCP 工具 | 方法 | 端点 | CLI 命令 |
| --- | --- | --- | --- |
| `create_model` | POST | `/models` | `model create` |
| `list_models` | GET | `/models` | `model list` |
| `get_model` | GET | `/models/{model_id}` | `model get` |

## 同步（CLI 独有）

| 操作 | 端点 | CLI 命令 |
| --- | --- | --- |
| 初始化本地目录 | — | `sync init` |
| 状态比对 | `GET /knowledge/{id}`（`--remote`） | `sync status` |
| 推送新增 / 更新 | `POST /knowledge-bases/{kb}/knowledge/manual`、`PUT /knowledge/manual/{id}`、`POST /knowledge/{id}/reparse`、`POST /knowledge/folder` | `sync push` |
| 拉取 | `GET /knowledge/{id}` → 写本地 | `sync pull` |

## 覆盖度

- MCP 工具总数：**31**
- CLI 覆盖：**31/31**
- 额外端点：`tenant get`、`kb update`
- 同步能力：MCP 不具备
