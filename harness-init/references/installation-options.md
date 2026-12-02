# 初始化模式与安装计划

先检查目标 Git 状态、已有规则和相关配置，按[扫描清单](scan-checklist.md)只读识别项目现状。开始时先展示计划，再连续推进；普通安装不增加额外批准关卡。需要覆盖已有不同版本或改变用户原规则时，先展示具体差异并取得对应授权。

| 初始化模式 | 适用场景 | 写入边界 |
| --- | --- | --- |
| `full` 完整初始化（默认） | 新项目、同项目空分支，或用户明确要求补齐 Harness | 新建缺失的 AGENTS.md、规范及项目内技能；已有规则、源码和文档保留；按需补 MCP 配置 |
| `skills` 他人协作安装 | 只补技能/MCP，或明确要求保持当前项目内容 | 不新建或改写 AGENTS.md、docs/ai、源码；仅在首次创建 `.agents` 时向 `.gitignore` 追加 `/.agents/`；只安装项目内技能、运行时及缺少的 MCP 声明 |

`.agents` 只在首次安装（目录不存在）时创建，并在同一次安装中向 `.gitignore` 追加 `/.agents/` 及所选模式的其余忽略项。目录已存在时跳过该步骤，不因缺少某条忽略规则而修改 `.gitignore`；`full` 的文档与技能安装仍按"仅补缺失"执行。

用户已明确模式时直接采用；没有说明时按 `full` 的"仅补缺失、不覆盖已有内容"执行。初始化模式不等于 development-workflow 的研发模式 1–6，不重复询问已有选择。

```
目标项目：<绝对路径>
初始化模式：full / skills
安装位置：当前项目（默认 `.agents/skills/`，不绑定特定 AI 工具）
基线：auto / snapshot / generic（仅 full 影响项目文档）
测试 MCP：auto（首次初始化默认实际安装）/ detect（只读检查）/ skip
已有内容：哪些将保留，哪些将新建，哪些存在冲突
```

- `auto`：目标 POM artifactId 或 Git remote 仓库名与快照身份匹配时采用 snapshot，否则采用 generic；仅目录同名不足以识别同项目。
- `snapshot`：精确复现包内当前项目快照，适合同项目空分支；无法自动识别空分支时显式指定。不要将快照中的业务事实直接套到其他项目。
- `generic`：生成同样的质量入口与目录骨架，项目名按目标填写，技术栈与业务事实经扫描适配；没有证据的内容注明未识别。文档基线与技术栈 profile 分开选择：识别为 Java 时原样复制 java-conventions.md、database-conventions.md；仅非 Java 使用 language-conventions.md 后备。
- 技能默认安装到当前项目 `.agents/skills/`，不绑定任何 AI 工具，也不读取全局技能或全局 MCP 配置；仅在目标项目明确要求客户端专属目录时才显式选择 `.claude/skills/` 等布局。只修改目标项目配置。
- 目录结构沿用当前项目基线；通用入口规则和适用质量规则以当前项目原文为准，不另写精简版。项目名、技术栈、模块及业务事实按目标项目适配，编码规范文件名可随实际语言变化。


`full` 的安装结果单独给出 `documentValidation`（含 AGENTS）与 `contentReview`。generic 骨架含待填写槽位时为 partial，需要继续适配；已有标题冲突按保护规则保留并报告。知识沉淀依赖 weknora-cli，`--skills` 不接受仅选择 knowledge-sediment。MCP 兼容布局同样只认项目配置，不借全局声明跳过项目安装。

通用章节复刻：AGENTS 从“质量与操作边界”起的原文与 snapshot 对照，包含“会话启动技能检查”的目录列举、静默通过及获取命令。只有明确选择技能子集或客户端路径时允许对应的受控适配。Java 两份规范采用整文件字节校验；项目事实单独填写，不能在复刻文件中追加“适用事实”。`--profile auto` 根据 Maven/Gradle 构建入口或 Java 源码选择；可显式指定 generic 或已注册 profile。已有误装的 language-conventions.md 保留并报告，需在授权范围内合并/归档，不能继续作为 Java 默认规范。
