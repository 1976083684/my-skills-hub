---
name: harness-init
description: Harness 的项目级安装器。把项目规则入口、质量规范、研发流程技能、知识沉淀与知识库桥接、MCP 工具安装到当前项目，并校验安装结果；不写业务代码，不绑定特定 AI 工具。支持完整初始化、只补技能、只读检查和旧项目纠正。用于新项目缺少规则、旧项目规范散落，或需要补齐、检查、纠正 Harness 时。
---

# Harness 初始化

## 这个技能是什么

Harness 是围绕 AI 模型搭建的整套工作环境和流程，业界概括为 **Agent = 模型 + Harness**。它包含项目规则、分层文档、项目内技能、工具与 MCP、任务编排、测试反馈和架构约束，目标是让 AI 持续、稳定地完成整个项目，而不只是回答一次问题。

本技能是 Harness 的**项目级安装器**：

- 把上述环境落地到目标项目内，包括 `AGENTS.md` 入口、`docs/ai/` 规范、项目内技能、MCP 声明和运行时隔离规则。
- 它不写业务代码，也不替目标项目做架构决策；
- 规则内容以目标项目已有源码、构建配置和团队约定为准，本包只负责把骨架装齐、把已有内容保护好、把未核实项标成待核实。

## 解决什么问题

- **新项目没有规则**：AI 只能凭默认习惯改代码，改动范围、架构边界和交付口径不可控。
- **旧项目规则散落**：规范留在个人记忆、聊天记录或过时 README 里，新会话读不到、读不全。
- **上下文装不下**：大任务一次性推进，方案和约束被冲淡，最后留下跑不通的代码；需要入口文档按需加载、分阶段推进。
- **AI 缺少执行和验证能力**：只有文本输出，不能自己查资料、跑测试、开浏览器验证，也无法在失败后自查修复。
- **工作流无法复用**：一套打磨好的流程带不到下一个仓库，每换项目都要重新讲一遍。
- **质量随迭代下滑**：缺少自审、独立审查和知识沉淀，重复代码和技术债持续累积。

可移植边界：

- 默认安装器需要 Python 3.9+；使用 Codex TOML 兼容分支及内置测试套件时要求 Python 3.11+；
- 浏览器 MCP 另需 Node/npm（当前内置 Playwright）和安装依赖所需网络。

目标环境不满足时，文件可以安装，但安装器不能运行。

## 必须初始化什么

这里展示 Harness 在项目中的落地架构：规则入口负责导航，分层文档约束质量，技能承接流程，工具提供执行能力。

下面以默认 `full` 模式为例；`skills` 模式只补项目内技能与工具，不写项目规则和规范文档。

```
目标项目/
├── AGENTS.md                         项目规则主入口：规范导航、质量边界、自审与收尾
├── docs/ai/                          分层规范（full 必需）
│   ├── architecture/
│   │   ├── code-map.md               模块职责、源码目录与定位入口
│   │   └── boundaries.md             系统组成、分层与依赖约束
│   ├── conventions/
│   │   ├── java-conventions.md       Java 项目原样复刻；其他技术栈按 profile 选择
│   │   └── database-conventions.md   Java 组合原文复刻；其他技术栈按 profile 选择
│   ├── test/
│   │   └── test-conventions.md       测试范围、断言与结论边界
│   └── review/
│       └── review.md                 自审及所选独立审查的判定口径
├── .agents/skills/                   项目内技能，不依赖全局安装
│   ├── harness-init/                本安装器，支持后续补齐、检查与迁移复用
│   ├── knowledge-sediment/          知识沉淀收尾（默认必备，与 weknora-cli 配套）
│   ├── weknora-cli/                 知识库访问与连接配置（默认必备）
│   └── development-workflow/        可选研发流程，可用 --skills 选择
├── .mcp.json                        项目级工具声明（按 --mcp 处理，当前内置 Playwright）
├── .harness/                        按需生成的本地运行时与备份，不进入版本库
└── .gitignore                       隔离技能目录、过程产物、凭证与缓存
```

**必须落地的内容**：

- `full` 补齐规则入口、架构与质量规范，并安装所选技能；
- 默认知识能力由 knowledge-sediment 与 weknora-cli 配套提供，development-workflow 可选。
- 知识技能未选择时，入口也不保留强制沉淀与启动补装要求。忽略项仅在首次创建 `.agents` 时追加，具体边界见下方安装计划。

**必须核实的项目事实**：技术栈与框架版本、模块清单与源码目录、业务领域与数据模型、数据库方言与迁移方式、构建与测试命令、团队已有 CI 与规范、项目身份（仓库名、artifactId）。AGENTS 的固定章节名为“项目概览”，项目事实填写在该章节正文，不能把正文类别改成标题。目录骨架可以复用，这些事实必须扫描目标项目后填写，不能照搬来源项目；没有证据时注明待核实。

**按需启用的能力**：MCP 工具按安装选项处理，首次初始化默认检测并安装；快照基线只用于同项目空分支。知识库远端连通需填写目标连接配置并单独验证，本地技能安装完成不等于远端已打通。未安装或未验证时如实报告。

## Harness 初始化落地

**骨架固定、通用内容原文复用、项目内容按事实生成。** 标题骨架与正文是两项独立约束：固定标题的文字、级别、编号和顺序不得因项目事实不同而改写；此约束包括 AGENTS.md 的“项目概览”，不得替换为“项目事实”；正文必须回答所属标题的问题。具体边界、可变槽位及逐节验收见[文档骨架与内容契约](references/document-contract.md)。 `full` 必须补齐上方基本骨架；技能与工具按选择安装。已有文件默认保留，差异先列明，覆盖须取得对应授权。缺少事实时标注待核实，不套用其他项目结论。

初始化前按[扫描清单](references/scan-checklist.md)检查 Git、项目规则、源码、构建与运行环境，展示目标路径、模式、基线、所选技能/MCP 和新建/保留/冲突项后连续推进。默认 `full`；仅补技能用 `skills`。参数与写入边界按需查阅[安装计划](references/installation-options.md)。各阶段简要报告结果；不适用时说明跳过原因。

### 第一阶段：落地规则与规范

**参考**：[文档映射](references/templates.md)、[通用骨架](assets/generic-project-docs/)；同项目空分支可用[项目快照](assets/project-docs/)。

- `full` 补齐 `AGENTS.md` 与 `docs/ai/`；`skills` 仅读取已有约定。
- 通用入口、质量边界和适用规范原文复用，不另写精简版；包括“会话启动技能检查”在内的通用章节必须正文逐字一致，不能只保证标题一致；项目概览、架构和代码地图依据目标事实填写；Java 编码/数据库规范属于整文件复刻资源，不因目标框架不同而重写。框架适用性及差异在项目概览或架构说明中交代，不污染规范原文。Java 项目按 `assets/convention-profiles.json` 自动识别，原样安装参考项目的 java-conventions.md 与 database-conventions.md；不得生成 language-conventions.md，也不改写、精简或追加这两份原文。非 Java 项目使用 generic 后备，新增技术栈通过 profile 资源扩展。
- 项目概览、架构和代码地图先保留固定标题，再逐节填写目标事实；不适用或未知项在对应章节说明。通用段落与 Java 规范整文件复刻，不参与上述改写，也不追加“项目适用事实”。代码地图仅模块名与职责槽位随目标变化；语言文件名及主标题仅按契约适配。
- 完成标准：AGENTS 与六份规范的骨架齐全、导航有效、事实有依据；按契约逐节检查标题与正文对应关系。研发阶段与报告约定归流程技能，不在项目规范中重复规定。

### 第二阶段：安装技能与测试工具

**参考**：[技能资源](assets/skills/)、[浏览器 MCP 依赖](assets/browser-mcp/)、[安装器](scripts/install_bundle.py)与 [MCP 安装脚本](scripts/install_mcp.py)。

- 原样安装所选技能及模板，并安装 harness-init 自身；development-workflow 可选，其测试与审查报告使用内置模板。其他项目自有技能保留。
- MCP 默认 `auto`，按本机环境安装缺失运行时并补项目 `.mcp.json`；`detect` 仅检查，`skip` 跳过。保留已有字段与同名服务，不读取全局配置或搬用其他机器的绝对路径。
- 完成标准：所选资源齐全；分别记录 MCP 已配置、运行时自检与客户端加载状态。依赖缺失、配置损坏或版本冲突时保留原内容并报告。

### 第三阶段：接通知识沉淀入口

**参考**：[沉淀规则](assets/skills/knowledge-sediment/SKILL.md)、[类型配置](assets/skills/knowledge-sediment/config.json)、[知识库 CLI](assets/skills/weknora-cli/SKILL.md)与[连接模板](assets/skills/weknora-cli/.weknora.env.example)。

- 配套安装 knowledge-sediment 与 weknora-cli；`full` 接入任务收尾入口，`skills` 不改已有入口。未选择知识能力时标记 `not_selected`，`full` 生成的入口不强制沉淀或补装知识技能。
- 配置模板原样复用；目标缺少 `.weknora.env` 时生成 `××××` 占位配置，已有配置保留，不复制来源凭证、缓存或上传台账。有有效配置且授权包含只读连通检查时，运行目标 `weknora.py selftest`。
- 完成标准：本地依赖与模板可读取，远端状态单独报告为已验证或待配置/验证。初始化不授权知识上传、覆盖、删除或发布。

### 第四阶段：验证与交付

**参考**：[交付核对清单](references/scan-checklist.md)、[资源清单](bundle-manifest.json)与[安装器测试](tests/test_install.py)。

- 核对文件、SHA-256、相对链接、模板与重复安装幂等性；确认已有内容、凭证及未选择范围得到保护。`.gitignore` 仅按首次创建 `.agents` 的规则追加。
- `full` 在事实适配后运行 `python <本技能目录>/scripts/validate_documents.py --project-root <目标项目> --baseline <generic或snapshot>` 检查固定标题、层级、顺序和占位残留；再人工核对各节正文的职责、事实依据与不适用说明。脚本结构通过不代表内容语义通过，安装器生成骨架不等于完整初始化完成。已有不符合结构的文件只报告，不越权覆盖。
- `full` 检查骨架与项目事实；`skills` 确认原有规则、文档和源码未变。分别核对选择与未选择研发流程时的入口和收尾行为。
- 交付说明实际安装路径、新建/保留/冲突项及各阶段验证结果。文件齐全、工具可用、远端连通分别给结论；未执行的客户端重载、浏览器操作、业务测试及知识库读写列为未验证，不自动生成业务测试或审查报告。

## 已有非标准项目的边界

`full` 默认**只补缺失、不纠正已有内容**。目标项目已经有一套不标准、错位或过时的 Harness 时：

- 缺的文件会被补齐；已有文件原样保留；重装不意味着旧标题已纠正，必须查看自动结构校验并报告保留差异，可能与新补文件并存（例如两份审查规则、两套流程技能）。
- 技能不同版本按整组保留并报告冲突，不会部分覆盖；需要更新时先审阅差异，取得授权后使用 `--overwrite-skills`，旧文件备份到 `.harness/backups/`。
- 先用 `--check` 只读列出缺失、冲突、错位和已废弃文档，不写文件；确认要纠正后再使用 `--normalize`，把已知错位/废弃文档移动到 `.harness/backups/normalize-*/legacy/` 并补齐规范。归档不删除原文，也不覆盖已存在的冲突文档；冲突内容仍需逐项确认后手工合并。
- 交付报告必须区分"新建"与"保留"，不能因为新建项目齐全就声称原项目已规范化。`--check` 与 `--normalize` 不能同时使用。

## 执行入口

```
# 空项目或同项目空分支：完整安装；auto 无法识别时可指定 snapshot
python <本技能目录>/scripts/install_bundle.py --project-root <目标项目绝对路径> --mode full --baseline auto --mcp auto

# 他人协作：只补项目内技能与 MCP，不改其原有规则和文档
python <本技能目录>/scripts/install_bundle.py --project-root <目标项目绝对路径> --mode skills --mcp auto

# 仅预览计划，不写文件、不安装依赖
python <本技能目录>/scripts/install_bundle.py --project-root <目标项目绝对路径> --mode full --baseline generic --mcp detect --dry-run

# 只读检查已有项目：缺失、冲突、错位、废弃文档，不写文件
python <本技能目录>/scripts/install_bundle.py --project-root <目标项目绝对路径> --check

# 纠正非标准项目：归档已知错位/废弃文档到 .harness/backups 后补齐
python <本技能目录>/scripts/install_bundle.py --project-root <目标项目绝对路径> --mode full --normalize

# 不装知识桥接，只装研发流程
python <本技能目录>/scripts/install_bundle.py --project-root <目标项目绝对路径> --mode skills --skills development-workflow --mcp skip
```

安装源码、资源和清单由本包统一分发，更新后须同步资源与 manifest，不能只改提示词。
