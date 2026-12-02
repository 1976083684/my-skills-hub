# weknora-cli 设计文档

日期：2026-11-30
状态：已实现并通过只读/写入集成验证

## 1. 目标

让任意项目通过一个可复制的 skill 获得 WeKnora 知识库能力，**完整覆盖 WeKnora MCP Server 的 31 个工具**，同时保留本地文档同步能力。

非目标：

- 不替代 MCP 协议，不自动注册 MCP 工具
- 不内置密钥
- 不做知识内容的语义加工（由调用方 agent 完成）

## 2. 核心决策

| 决策 | 选择 | 理由 |
| --- | --- | --- |
| 能力载体 | Python 单文件 CLI | skill 无法注册 MCP 工具；目标项目不保证有 uv/源码；Python 标准库足以处理 JSON、SSE、multipart |
| 依赖 | 仅 Python 3.8+ 标准库 | Windows/Linux/macOS 通用；不依赖 curl/awk/sha256sum/jq |
| 命名 | `weknora-cli` | 明确后端与形态；与旧 `weknora-kb` 区分；必要时可改名 |
| MCP 定位 | 可选的远程 HTTP 通道 | 本地 stdio MCP 绑定 uv + 源码绝对路径，不可移植；官方已提供内置 Streamable HTTP MCP |
| 写入通道 | 统一走 CLI | MCP 无备份/manifest，混用会导致行为不一致 |
| 同步能力 | 迁移旧 `kb.sh` 语义 | `.kb/` 为事实源，manifest 格式保持兼容 |

## 3. 架构

```
SKILL.md            行为层：触发条件、检索路由、回答规范、红线
weknora.py          能力层：31 个 REST 能力 + sync 子命令
templates/          凭证与可选 MCP 配置模板
docs/               设计与端点映射
```

## 4. 命令模型

- 两层子命令：资源域 + 操作，如 `knowledge add-text`
- 全局选项可放在子命令前后（`hoist_global_options` 预处理）
- 输出默认格式化 JSON；`--raw` 紧凑 JSON；`-q` 人类可读摘要
- 删除类必须 `--yes`
- 所有 `--kb` 支持名称或 UUID

## 5. 配置与安全

优先级：`--config` > 环境变量 > `<技能目录>/.weknora.env`（与 SKILL.md 同级）> `./.weknora.env` > `./.kb/kb.env` > `~/.weknora/env`。空值不覆盖下层。

- 主配置文件随技能目录外置，环境切换/地址变更只改这一处；缺失时错误信息打印其绝对路径并提示 `config init`
- `config path|show|init` 用于核对来源与生成模板

- 密钥只从配置读取，不写入代码和 MCP 模板（模板使用 `${WEKNORA_API_KEY}`）
- 上传默认限制在当前项目目录内，`--allow-any-path` 放宽
- verbose 只打印方法和路径，不打印请求头
- 删除、写入前由 SKILL.md 要求向用户确认

## 6. 实测服务端行为（2026-11-30，brainhub.hmglog.com）

| 现象 | 结论 | 处理 |
| --- | --- | --- |
| `kb create` 不传 embedding 模型 | 文档长期 `processing`，无法检索 | 文档与 SKILL.md 要求必须传 `--embedding-model-id` |
| manual 文本写入 | `status=publish` 后异步解析，约 10 秒可检索 | `sync push` 额外调用 `reparse` 并等待 |
| 混合检索 | `POST` + `query_text`，返回 `data` 列表 | `search` 使用 POST（旧 kb.sh 的 GET+body 非标准） |
| SSE 问答 | 事件含 `event:message` 行；references 体积大；生成耗时可超过 2 分钟 | 解析时忽略非 `data` 字段；默认读取超时 120 秒，可配 |
| API Key 权限 | 模型、租户接口返回 403 | `selftest` 将 403 标记为 SKIP，不判失败 |
| Wiki 端点 | 使用 `/knowledgebase/` 而非 `/knowledge-bases/` | 单独处理 |

## 7. 验证记录

| 用例 | 结果 |
| --- | --- |
| `selftest` | 4 通过、2 跳过（模型/租户 403）、0 失败 |
| `kb list` / `kb get` | 通过 |
| `search` | 通过，返回 chunk 与分数 |
| `wiki index` | 通过 |
| `knowledge add-text`（带模型库） | 写入 → 解析 → 检索命中 |
| `kb create` / `kb delete` | 通过，临时库已清理 |
| `chat ask` | SSE 可通，服务端生成慢，需调大超时 |

## 8. 已知局限

- 模型/租户管理受 API Key 权限限制
- 同步只处理 Markdown（与旧 kb.sh 一致）
- 无并发控制；同一 `.kb` 目录不要并行 push
- RAG 问答速度取决于服务端 LLM 和检索配置

## 9. 后续可做

- 为 `knowledge add-text/update` 增加 `--wait`（轮询 parse_status）
- 增加 `--dry-run`
- 支持 `sync push` 并发与断点续传
- 若官方内置 MCP 端点可用，增加 `--mcp-url` 一键配置（已支持）
