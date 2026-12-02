---
name: weknora-cli
description: 用命令行访问 WeKnora 知识库，覆盖 MCP 全部能力：列知识库、混合检索、Wiki 检索/阅读、RAG 问答、知识条目增删改查、分块管理、Agent/模型/租户查询，以及本地 .kb 目录同步。当用户要查项目知识库、找历史方案或决策、检索 PRD/技术设计、做知识库问答、上传或更新文档、同步项目资料时使用。触发词：查知识库、知识库检索、WeKnora、weknora-cli、知识库问答、上传到知识库、同步知识库。
---

# weknora-cli 使用指南

## 这是什么

一个**可移植的 WeKnora 知识库命令行客户端**，只有 Python 标准库依赖。它把 WeKnora MCP Server 的 31 个工具全部映射成 CLI 命令，因此：

- 目标项目**不需要** uv、不需要 WeKnora 源码、不需要配置 MCP
- 复制目录（模板生成后即为完整可用，含 `.weknora.env`）
- 额外提供 MCP 没有的本地同步能力（备份、manifest、冲突检测）

## 安装到项目

由项目内的 harness-init 技能统一安装，不再提供独立安装脚本：

```bash
python .agents/skills/harness-init/scripts/install_bundle.py \
  --project-root /path/to/project --mode skills --mcp skip
```

安装时若**技能目录（与 SKILL.md 同级）**下不存在 `.weknora.env`，会按模板生成该文件，三项值均为 `××××` 占位；已有配置原样保留，不会覆盖。填写真实地址、API Key 和知识库后，运行 `python <技能目录>/weknora.py selftest` 做只读自检。需要从零使用本技能时，也可直接复制整个技能目录，安装器不是运行依赖。

## 配置

配置文件固定放在技能目录、和 `SKILL.md` 同级，随技能一起分发：

```
<技能目录>/.weknora.env
```

优先级（从高到低）：`--config 文件` > 环境变量 > `<技能目录>/.weknora.env` > `./.weknora.env` > `./.kb/kb.env` > `~/.weknora/env`。空值不覆盖下层配置。

`.weknora.env`（一行一个 `KEY=VALUE`，行内不要跟注释，值不需要引号）：

```bash
WEKNORA_BASE_URL=https://brainhub.hmglog.com/api/v1
WEKNORA_API_KEY=sk-xxx
# 可选：默认知识库（名称或 UUID）；不填则命令必须传 --kb
WEKNORA_KB_ID=DMS 项目开发知识库-L3
# 可选：请求超时（秒），默认 60；调小更快失败，调大适应慢接口
WEKNORA_TIMEOUT=60
# 可选：RAG 问答（chat ask / ask-agent）读取超时（秒），默认 120，可单独调大
WEKNORA_CHAT_TIMEOUT=120
# 可选：false 时跳过 SSL 校验（仅自签名开发环境）
WEKNORA_VERIFY_SSL=true
```

默认知识库生效后，`search`、`wiki *`、`knowledge list/add-*`、`chat ask`、`session create` 不传 `--kb` 时使用 `WEKNORA_KB_ID`，显式 `--kb` 仍可临时覆盖。

**切换测试环境或服务地址变更时，只改这一个文件**：

```bash
$CLI config init     # 文件不存在时生成模板（不覆盖已有文件，覆盖加 --force）
$CLI config show     # 查看各配置来源、当前地址与脱敏 Key
$CLI config path     # 只输出当前生效配置文件的绝对路径
```

配置缺失时 CLI 会直接打印该文件的绝对路径，提示去那里填写。

> `.weknora.env` 含密钥，不要提交到 git；技能目录位于被忽略的路径（如 `.agents/`）时天然安全，否则需单独加入 `.gitignore`。

## 快速开始

```bash
CLI="python <本skill目录>/weknora.py"

# 0. 先自检，确认连通性和权限
$CLI selftest

# 1. 看有哪些知识库（名称和 ID 都支持直接传）
$CLI kb list -q

# 2. 检索
$CLI search "CMS 项目 架构" --kb "CMS项目开发知识库-mjh" --top 5 -q

# 3. 知识库问答（自动建会话）
$CLI chat ask "项目用了什么缓存方案？" --kb "CMS项目开发知识库-mjh" -q
```

全局选项（放子命令前后都可以）：

| 选项 | 说明 |
| --- | --- |
| `--config FILE` | 指定配置文件 |
| `--base-url` / `--api-key` | 覆盖配置 |
| `--timeout N` / `--insecure` | 超时 / 跳过 SSL 校验 |
| `--raw` | 紧凑 JSON，便于管道处理 |
| `-q, --quiet` | 人类可读的简短输出 |
| `-v, --verbose` | 打印请求方法与路径（不打印密钥） |

## 命令参考

### 配置

```bash
$CLI config path     # 当前生效配置文件的绝对路径
$CLI config show     # 各配置来源、服务地址、脱敏 Key
$CLI config init [--force]   # 在技能目录生成 .weknora.env 模板
```

### 知识库

```bash
$CLI kb list [--shared]              # 列出知识库，--shared 含共享库
$CLI kb get <名称|ID>
$CLI kb create <名称> [--description ...] \
     [--embedding-model-id ID] [--summary-model-id ID] [--config-json JSON]
$CLI kb update <名称|ID> [--name ...] [--description ...] [--config-json JSON]
$CLI kb delete <名称|ID> --yes
```

> 新建知识库必须指定 `--embedding-model-id`，否则文档会一直卡在 processing。
> 可从已有库的 `kb get` 输出里抄模型 ID。

### 检索

```bash
$CLI search <查询> --kb <名称|ID> [--top 5] [--vt 0.5] [--kt 0.3]
```

`--vt` 向量阈值、`--kt` 关键词阈值。`-q` 输出每条结果的分数、标题、chunk 序号和 300 字预览。

### 知识条目

```bash
$CLI knowledge list --kb <...> [--page 1] [--page-size 20] [--folder PATH]
$CLI knowledge get <knowledge_id>

# 文本创建：--file 读文件，--content 直接传，或 stdin
# --folder 在创建时一次落位：先定目录，等主解析结束后自动移入，不做二次移动
$CLI knowledge add-text --kb <...> --title "标题" --file ./doc.md --folder 技术方案
$CLI knowledge add-text --kb <...> --title "标题" --content "正文" --status draft

# 文件上传（默认只允许项目目录内）
$CLI knowledge add-file --kb <...> ./docs/design.pdf [--name docs/design.pdf] [--folder 产品PRD]

# URL 导入
$CLI knowledge add-url --kb <...> https://example.com/article [--folder 技术方案]

# 更新 manual 条目
$CLI knowledge update <knowledge_id> --file ./doc.md [--title "新标题"]

$CLI knowledge delete <knowledge_id> --yes
```

### 分块

```bash
$CLI chunk list <knowledge_id> [--page 1] [--page-size 20]
$CLI chunk delete <knowledge_id> <chunk_id> --yes
```

### Wiki

```bash
$CLI wiki search "关键词" --kb <...> [--limit 10]
$CLI wiki index --kb <...> [--limit 50]
$CLI wiki read <slug> --kb <...>
```

`wiki index` 返回按类型分组的目录和导言；`wiki read` 的 slug 形如 `entity/acme-corp`、`concept/rag`。

### 问答

```bash
# RAG：先检索再生成，可指定多个库
$CLI chat ask "问题" --kb 库A --kb 库B [--session ID|auto] [--web]

# Agent：由 Agent 自主调用工具
$CLI chat ask-agent "问题" --agent <名称|ID> [--kb <...>] [--web]
```

- 不传 `--session` 或传 `auto` 会自动创建会话
- `-q` 只输出答案；默认输出 `{answer, references, session_id}`
- 服务端生成可能较慢，默认读取超时 120 秒，可用 `WEKNORA_CHAT_TIMEOUT` 调整

### 会话 / Agent / 模型 / 租户

```bash
$CLI session create --kb <...> [--title ...] [--max-rounds 5]
$CLI session list|get|delete ...
$CLI agent list [--page-size 50]
$CLI agent get <名称|ID>
$CLI model list|get|create ...
$CLI tenant list|get|create ...
```

模型和租户管理需要 API Key 具备相应权限，否则返回 403。

### 本地同步（.kb）

```bash
$CLI sync init <知识库名称|ID> [--name 显示名]   # 初始化 .kb 目录
$CLI sync index                                    # 重建 index.md
$CLI sync status [--remote]                        # 本地/远端状态比对
$CLI sync push [路径] [--force]                    # 推送（自动备份）
$CLI sync pull <路径|all> [--force]                # 拉取（自动备份）
```

同步规则：

- 本地 `.kb/` 是唯一事实源，WeKnora 只是检索索引
- `push`/`pull` 前自动备份到 `.sync/backups/<时间戳>/`
- 冲突不自动覆盖，远端版本留档到 `.sync/conflicts/`，人工合并后 `--force`
- 文件夹按本地目录结构自动归位

## Agent 使用规范

### 什么时候用

| 用户意图 | 动作 |
| --- | --- |
| 问项目历史、方案、决策、规范 | `search`，不够再 `wiki` |
| 问某个概念/模块在知识库里怎么定义 | `search` + `wiki read` |
| 需要综合结论或跨文档归纳 | `chat ask`，并说明是 RAG 生成 |
| 查当前有哪些库/条目 | `kb list` / `knowledge list` |
| 记录新文档、更新旧文档 | `knowledge add-*` / `sync push` |
| 维护本地知识库目录 | `sync status` → `sync push` |

### 检索路由（由轻到重）

1. `search` 拿片段（默认，最便宜）
2. 片段不足或需要结构化内容 → `wiki search` → `wiki read`
3. 需要综合答案 → `chat ask`（明确标注「RAG 生成」并附引用）
4. 需要 Agent 多步推理 → `chat ask-agent`

### 回答规范

- 引用知识库内容时必须带来源标题；多个来源分别标注
- 检索无结果就明确说「知识库中没有找到」，禁止用通识补写成知识库结论
- 区分「知识库原文」与「模型总结」
- 不要编造 knowledge_id、slug 或文件路径

### 红线

- 删除知识库/条目/分块前必须先向用户确认，并加 `--yes`
- 上传/更新文档前确认目标知识库，避免写错库
- 同步前先 `sync status`，有 CONFLICT 不要自行 `--force`
- 所有调用走 `weknora.py`，不要直接 curl，否则绕过鉴权、超时和备份逻辑

## 排错

| 现象 | 处理 |
| --- | --- |
| `缺少 WEKNORA_API_KEY` | 编辑技能目录 `.weknora.env`（与 SKILL.md 同级）；不存在先 `config init` |
| `HTTP 403 Forbidden` | API Key 权限范围不足，换 Key 或去掉该操作 |
| 上传后一直 `processing` | 知识库缺 embedding 模型，用 `kb create --embedding-model-id` 重建 |
| 检索无结果但条目存在 | 索引是异步的，等 10–30 秒再试；或检查 `parse_status` |
| `chat` 超时 | 服务端 LLM 生成慢，调大 `WEKNORA_CHAT_TIMEOUT`，或改用 `search` |
| 中文乱码 | 使用 Git Bash / PowerShell 7，并确认终端为 UTF-8 |
| 文件上传被拒 | 默认只允许项目目录内；确需其他目录加 `--allow-any-path` |

## 与 MCP 的关系

- 会话中已有 `mcp__weknora__*` 工具时，**只读检索/问答**可以优先用 MCP，体验更直接
- **写入、删除、同步一律走 CLI**，保证备份和 manifest 一致
- 需要 MCP 时优先用官方内置的远程 Streamable HTTP 端点，不要用本地 stdio（依赖 uv + 源码，不可移植）

完整端点对照见 `docs/API-MAPPING.md`。
