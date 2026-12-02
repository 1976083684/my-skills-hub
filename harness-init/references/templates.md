# 项目基线与资源映射

项目质量规范与研发流程分开维护。安装器只有 `full` 写项目骨架；`skills` 不写本节任何文档，也不创建固定任务记录。`.gitignore` 仅在首次创建 `.agents` 时追加 `/.agents/`，两种模式一致。

标题与正文分别验收，固定标题及可变槽位见[文档骨架与内容契约](document-contract.md)。generic 与 snapshot 共用参考项目的主题结构，不因跨项目初始化简化章节。

## 两类项目文档基线

| 基线 | 来源 | 使用边界 |
| --- | --- | --- |
| snapshot | `assets/project-docs/` | 当前项目的真实 AGENTS.md 与 docs/ai 快照；同项目缺少 Harness 的分支可按字节复现 |
| generic | `assets/generic-project-docs/` | 项目概览与架构按目标填写，通用段落原文复刻；Java 自动选用原样 Java 规范组合，非 Java 使用后备规范 |

`auto` 根据目标项目身份决定；同项目空分支无法识别时显式指定 snapshot，其他项目不要直接套用快照业务事实。已有文件默认保留；需要修改旧规则时展示差异并取得该范围的授权。

目录层级以当前项目为基准，编码规范文件名可按目标技术栈调整。`--capture-project` 将当前 AGENTS.md 的首段说明、“质量与操作边界”及后续通用段落原文同步到 generic，快照则整文件复制；测试规范全文同步，审查规范整文件原样同步，不插入额外说明。项目事实和规范导航中的技术栈差异单独保留，不混入通用段落。

| 安装位置 | 职责 |
| --- | --- |
| AGENTS.md | 固定“项目概览”章节（正文为目标项目事实）、质量边界、规范导航、必做自审、简短知识沉淀收尾入口、可选研发流程入口 |
| docs/ai/architecture/code-map.md | 实际模块职责、源码目录及定位入口 |
| docs/ai/architecture/boundaries.md | 系统组成、分层及依赖约束，区分事实与待核实项 |
| docs/ai/conventions/java-conventions.md | snapshot 基线的 Java 编码约定；Java profile 原样使用 java-conventions.md；非 Java 使用通用后备，后续技术栈通过注册表扩展 |
| docs/ai/conventions/database-conventions.md | Java profile 整文件原样复刻；具体项目数据库事实与适用性写入概览或架构说明 |
| docs/ai/test/test-conventions.md | 按适用维度、风险、断言和结论边界约束测试，不描述产物 |
| docs/ai/review/review.md | 代码自审及所选独立审查的判定口径，不强制报告或目录 |

不再生成 `docs/ai/workflows/development.md`、任务记录模板或固定产物约定；这些职责全部归入可选 development-workflow。

## 项目内技能

本包提供 development-workflow、knowledge-sediment、weknora-cli，并将 harness-init 自身安装到目标项目。knowledge-sediment 与 weknora-cli 为知识能力组合，development-workflow 可选，可通过 `--skills` 选择；项目根之外的全局技能不作为运行依赖。会话启动技能检查同样只认项目内技能：项目内缺失时直接安装，不因全局已存在而跳过。

- development-workflow 统一维护模式、阶段、产物布局及内置 templates/，测试/审查报告不依赖其他报告技能。
- knowledge-sediment 维护自查价值、候选、直通名单、用户确认及结果回报；类型和模板来自它自己的 config.json。
- weknora-cli 承接知识库访问；包内仅含无凭证示例，目标连接配置需使用者填写，旧配置保留。
- 浏览器 MCP 的固定依赖资源位于 assets/browser-mcp/；安装器只写当前项目 `.mcp.json`，不绑定特定 AI 工具，也不分发某台机器的安装路径。

## 更新与验证

更新项目快照、泛用骨架或技能后同步 manifest；发布包前校验完整资源清单、哈希、重复安装、冲突保护、两种模式和两种基线。验证过程中不复制凭证、缓存、运行时 node_modules、上传台账或任务过程目录。业务源码、版本事实与真实执行结果分别从目标源码、构建配置与当前证据获取。

资源刷新：`--capture-project` 在写入前检查源项目的 AGENTS 与六份规范结构，拒绝标题漂移；不带该参数仅刷新技能时保留既有 snapshot 身份，不能用本机项目身份给旧快照重新贴标签。

通用章节复刻：AGENTS 从“质量与操作边界”起的原文与 snapshot 对照，包含“会话启动技能检查”的目录列举、静默通过及获取命令。只有明确选择技能子集或客户端路径时允许对应的受控适配。Java 两份规范采用整文件字节校验；项目事实单独填写，不能在复刻文件中追加“适用事实”。`--profile auto` 根据 Maven/Gradle 构建入口或 Java 源码选择；可显式指定 generic 或已注册 profile。已有误装的 language-conventions.md 保留并报告，需在授权范围内合并/归档，不能继续作为 Java 默认规范。
