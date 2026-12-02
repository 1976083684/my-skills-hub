# HMG hmg-cms-customer 主索引

使用简体中文，开始前检查 Git 状态并保护已有修改。项目规则约束架构、编码、安全及交付质量

## 快速导航

| 你想做什么 | 去哪里看 |
| --- | --- |
| 了解模块与代码目录 | [代码地图](docs/ai/architecture/code-map.md) |
| 了解系统架构与依赖约束 | [架构与分层说明](docs/ai/architecture/boundaries.md) |
| 了解编码规范 | [Java 规范](docs/ai/conventions/java-conventions.md) |
| 了解数据库规范 | [数据库规范](docs/ai/conventions/database-conventions.md) |
| 了解测试规范 | [测试规范](docs/ai/test/test-conventions.md) |
| 了解审查规则 | [审查规则](docs/ai/review/review.md) |


## 项目概览

hmg-cms-customer 是 HMG 平台客户侧（企业/客户端）CMS 后端微服务，多模块 Maven，通过 Nacos 注册发现与配置管理。

| 技术 | 说明 |
| --- | --- |
| **Java 17 / Spring Boot 3.x** | 语言与基础框架（Jakarta EE） |
| **Spring Cloud / OpenFeign** | 服务间调用 |
| **MyBatis-Plus + Mapper XML** | ORM 与数据访问；XML 按业务子目录分包 |
| **OceanBase / MySQL** | 生产 OceanBase（Oracle 兼容模式），dev/local 用 MySQL 驱动；动态数据源（druid），当前仅 master |
| **Nacos** | 注册中心 + 配置中心；生产连接配置在 Nacos，不入库 |
| **SpringDoc** | API 文档；接口契约以 Controller 注解 + API 模块 Feign/DTO + 运行时 `/v3/api-docs` 为准，无独立接口文档 |
| **Lombok** | `@Data`、`@RequiredArgsConstructor`、`@Slf4j` |
| **Maven** | 构建工具；可执行打包为 service、job 模块 |

| 模块 | 打包 | 说明 |
| --- | --- | --- |
| `hmg-cms-customer`（根） | pom | 聚合及父 POM，上级 com.hmg:hmg-common（[根 POM](pom.xml)） |
| `hmg-cms-customer-api` | jar | API 契约：Feign 接口 + 请求/响应 DTO（[API POM](hmg-cms-customer-api/pom.xml)） |
| `hmg-cms-customer-service` | 可执行 jar | Controller / Service / DAO / Convert / Config（[Service POM](hmg-cms-customer-service/pom.xml)） |
| `hmg-cms-customer-job` | 可执行 jar | SnailJob 调度任务，通过 Feign 触发业务服务内部接口（[Job POM](hmg-cms-customer-job/pom.xml)） |

## 质量与操作边界

- 遵循现有架构和公共契约，按实际改动评估兼容性、数据正确性、安全及异常边界；只修改本次授权任务范围。
- 代码修改按下节完成必做自审；独立审查、多人协作及正式报告按任务要求安排，未独立复核时如实说明。
- 保留用户已有成果。未经明确授权不提交、推送、合并、发布或部署；知识库上传、覆盖、删除及发布同样须取得明确授权。

## 代码修改后的必做自审

- 每次包含代码、SQL、可执行脚本或运行配置修改的任务，交付前必须实际读取当前[审查规则](docs/ai/review/review.md)，按本次最终 Diff 及必要调用链逐项自审。
- 发现问题后在授权范围内修复，并对修复后的最终版本复核；未解决的阻断级问题、规则不可读或自审未完成时，明确说明阻塞，不得声称代码已完整交付。
- 最终交付简要给出已读取的规则路径、自审覆盖范围、发现及处理结果、未验证项；无问题时也说明范围。自审不冒充独立复核，不强制因此生成正式报告。

## 任务结束知识沉淀（必做）

每次任务结束、最终答复前，必须读取并执行项目 [knowledge-sediment](.agents/skills/knowledge-sediment/SKILL.md) 技能，具体规则以该技能为准。

## 技能使用

优先读取项目内 `.agents/skills/`。  

需求分析、技术设计和测试执行等技能按任务需要使用；安装技能不改变项目质量标准。

### 可选研发流程入口

功能开发或缺陷修复时，若项目已安装且可读取 `.agents/skills/development-workflow/SKILL.md`，默认读取并采用该 skill；模式、阶段及交付安排仅在技能内维护。用户明确指定其他流程时按用户要求执行。纯分析、文档或模板调整不触发默认流程。

技能缺失或不可读时，按下节规则处理获取；未启用研发流程时直接依据项目规范继续，不要求选择编号模式或读取历史流程。可显式调用 `$development-workflow`。

## 会话启动技能检查

每次会话开始、处理任务前，用一次目录列举确认当前项目 `.agents/skills/` 下的目录名即可（可与首行 Git 状态检查合并为一条命令）；全局或其他项目已安装的技能不算当前项目已就位。

| 技能 | 要求 |
| --- | --- |
| `knowledge-sediment` | 必备 |
| `weknora-cli` | 必备 |
| `development-workflow` | 可选 |

- 两项必备目录均存在：静默通过，不输出提示、不读取 `SKILL.md`，直接处理任务；实际用到时再按需加载。
- 两项必备齐全：不自动获取 `development-workflow`；已安装时按任务需要使用。
- 任一必备缺失：不论全局是否存在，直接通过当前项目 `.agents/skills/harness-init/` 安装到当前项目 `.agents/skills/`，一并补齐缺失的 `knowledge-sediment`、`weknora-cli` 及尚未安装的 `development-workflow`；保留已有技能与修改，不阻塞与技能无关的任务。
- 项目内 `harness-init` 不存在时，从 `npx clawhub install harness-init --registry https://skillhub.hmglog.com` 获取；地址为空或不可用时说明原因，按项目规范继续，不阻塞与技能无关的任务。
