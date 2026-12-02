 # 编码规范（Java）

> 参考：《Java 开发手册（黄山版）》及本项目现有实现（核对日期 2026-11-12）。

## 1. 结构与命名

- 分层包（controller / service / dao 等）下按业务域建一级子包，禁止在分层根包平铺新类；子包用业务域名词，不按技术类型再嵌套分层；存量平铺类不强制搬迁，触及大改时顺手归位。
- 请求模型按资源分包、按用途拆类：查询 `Query{Resource}Req`（继承统一分页基类）、新增 `Add{Resource}Req`、修改 `Edit{Resource}Req` 各自独立；响应模型同理，分页/详情与下拉选项分别建类，均实现 `Serializable`。
- Service 接口与实现分离：`I{Resource}Service` + `impl/{Resource}ServiceImpl`；标准方法统一为 `queryById` / `queryPageList` / `queryList` / `insert` / `update` / `batchDelete`。
- 数据访问经 Repository 统一封装（继承统一 CRUD 基类），业务代码不直接调用 Mapper。
- 模型转换集中在 Convert 纯静态工具类，不在 Service 内散落转换逻辑。
- 枚举编码统一从 1 开始；需展示名称时用静态 `from` 方法组装。

## 2. 依赖与注入

- Lombok：`@Data`、构造注入用 `@RequiredArgsConstructor`（Controller 观察到的惯例），禁止字段注入。
- 日志：`@Slf4j`（Lombok），禁止手动声明 Logger。
- 实体：主实体继承 `com.hmg.common.mybatis.core.domain.BaseEntity`；关联实体实现 `Serializable`。

## 3. 数据访问

- MyBatis-Plus 优先；必要时用 XML（放 `resources/mapper/{子目录}/`，按业务子目录分包）。
- **软删除**：MP 自动处理 deleted（查询条件不重复写）；**XML 必须显式写 `deleted = 0`**。禁止物理删除。
- 空集合规避空 SQL：service 层提前短路，ids 为空直接返回 `Collections.emptyList()`。
- 空值判断：单对象 `Objects.isNull()/nonNull()`；集合 `CollectionUtils.isEmpty()/isNotEmpty()`。
- 数据源、方言和切换方式从应用配置及相关实现核对，数据库变更规则见数据库规范，凭证由配置管理提供。
- SQL 交付：涉及 SQL 变更提供 ddl 和 dml 两个文件，按版本/任务命名放 `sql/` 目录，见[数据库规范](database-conventions.md)。
- 事务方法内禁止远程调用、文件导入导出等耗时操作；catch 业务异常后必须原样重抛或显式回滚，禁止吞异常导致事务静默提交。
- MyBatis 动态 SQL 中 `${}` 仅用于列名、排序方向等白名单值，用户输入一律 `#{}`。

## 4. 接口与文档注解

- Controller 返回 `R<T>` / `R<PageResult<T>>`；现有资源以 POST 为主、混有 GET/DELETE，新接口沿用同模块相邻资源的既有风格（多数为 `/list`、`/detail`、`/add`、`/edit`），不自行引入新模式。
- Controller 中定义接口地址时尽量避免将参数直接拼接在 URL 中，如 `/user/{id}`，避免与资源 ID 混淆。
- VO/DTO 字段必须 `@Schema(description = "...")`；Controller 方法必须 `@Operation(summary = "...")`；自定义 VO 返回显式 `@ApiResponses` + `@Schema(implementation = XXX.class)`。
- 校验注解在请求 DTO 上（`@Valid @RequestBody`）；Controller 不写校验逻辑。

## 5. 异常与日志

- 业务异常：`throw new ServiceException(ErrorMessageEnum.XXX)`（错误码结构与前缀见 §9）。Controller 层由框架统一拦截返回 `R.fail(code, msg)`。
- 空值/非法入参用 `AssertUtil`（如 `AssertUtil.isNull(entity, "数据不存在")`）下沉到 Service 层。
- 日志级别：ERROR 系统/外部调用异常（必须带堆栈 `log.error("消息", e)`）；WARN 业务预期内异常、降级；INFO 关键业务操作（增删改）、外部接口入参出参、定时任务起止；DEBUG 禁止生产输出。
- INFO 日志统一键值对格式：`操作名 | key=value | key=value`。
- **禁止**：`System.out.println`；循环中 DEBUG 日志；打印密码/Token/身份证/手机号/银行卡等（必须脱敏）；拼接未转义用户输入（防日志注入）。
- catch 块必须处理：记日志（带堆栈）并重抛，或明确降级；禁止空 catch、禁止 `e.printStackTrace()`。
- 禁止在 finally 中 return；资源关闭用 try-with-resources。

## 6. 集合与数值

- `Collectors.toMap` 必须传 mergeFunction（key 冲突处理策略）；value 可能为 null 时改为手动收集。
- 金额用 `BigDecimal`，构造用 String 入参或 `BigDecimal.valueOf`，等值比较用 `compareTo`；禁止 float/double 存金额。
- foreach 循环内禁止 add/remove；删除元素用 `removeIf` 或迭代器。
- 有业务含义的字符串/数字禁止魔法值直出，定义为类内常量或枚举。
- `Arrays.asList` / `Collections.emptyList` 返回的集合不可增删，需要修改时 `new ArrayList<>(...)` 包装。

## 7. 并发

- 自定义 ThreadLocal 必须在 try-finally 中 `remove()`（线程池复用场景）。
- 使用线程池而非 `new Thread`；线程池显式声明队列容量与拒绝策略。
- 多资源同时加锁时按固定顺序（表名/资源名排序）；锁块内禁止 RPC 调用。

## 8. 注释约定

- 类/方法 Javadoc 说明业务意图；注释与 Excel 文案使用中性表述，不出现内部测试文件名等临时称谓。
- 敏感凭证一律走 Nacos/环境变量，不写进仓库（application.yml 中 `rms.exec-order.sync` 有明确注释示例）。
- 一切注释要求精简易懂不冗余

### 业务处理步骤注释（强制）

按方法实际承担的职责、业务规则和处理阶段判断是否需要编号步骤注释。适用范围覆盖 public、protected、private 方法及实际承载这些职责的类。

**判定两段式（行数初筛 + 阶段判定）：**

1. **初筛**：方法体 ≥ 15 行，进入步骤注释评估。
2. **判定**：满足以下任一，必须编写编号步骤注释：
   - 包含 ≥ 2 个有业务含义的处理阶段（校验、业务决策、状态变更、数据保存、留痕、文件操作等）；
   - 阶段间存在顺序、状态、事务或并发约束；
   - 含需解释依据的分支（幂等跳过、历史兼容、精度处理、补偿回滚等）。
3. **豁免**：方法体 < 15 行，或 ≥ 15 行但属单阶段同构逻辑（纯字段映射、连续同类 setter/add、单一透传），不写编号步骤注释；其中有隐藏业务约束的单点逻辑（如一行加锁背后的防死锁约定），用单行注释说明。

| 处理场景 | 注释要求 |
| --- | --- |
| Service业务处理及编排 | 说明校验、业务决策、状态变更、数据保存及日志等实际步骤，写明关键业务限制 |
| Handler、Processor、业务策略及规则处理 | 多阶段处理、组合规则、路由分支及业务副作用按阶段说明，包含Service外的实际业务逻辑 |
| 导入、导出、解析、数据转换及批处理 | 对读取、清洗、校验、关联、计算、落库、文件生成等实际阶段编号，解释关键格式和精度规则 |
| 异步任务、Job、Listener、Consumer | 说明上下文准备、幂等或状态检查、业务执行、成功失败处理、补偿及资源清理等适用阶段 |
| 复杂算法、兼容处理及并发控制 | 对预处理、计算、归并、历史格式回退、加锁及事务边界等逻辑阶段编号，并说明关键约束的原因 |

#### 编写方式

- 分工：类和方法的 Javadoc 说明职责、契约及必要边界；方法内步骤注释说明处理流程。步骤注释不重复方法签名与 Javadoc 已表达的信息（参数含义、返回值、抛出异常）。
- 编号：使用 `// 1. ...`、`// 2. ...`、`// 3. ...`，每个方法独立从 1 开始连续编号，按实际执行顺序排列，每个步骤紧贴其对应代码段，数量随实际流程确定；新增或修改逻辑时同步维护注释、编号和顺序。
- 内容：注释说明业务动作、处理对象及目的，例如"校验登记单归属及确认状态，确保当前企业可编辑该单据"。避免"处理数据""循环列表""调用方法"等空泛或逐行复述。
- 对重要分支、提前返回、事务、幂等、重试、回滚、精度、历史兼容及资源清理，解释业务依据或实现约束，按需要作为独立步骤或附在相应步骤下。
- 上限：单方法步骤数一般不超过 10 个；超过时优先拆分方法，而非继续编号。

示例（核销设置级联删除，摘自 WriteoffSettingServiceImpl#batchDelete）：

```java
@Override
@Transactional(rollbackFor = Exception.class)
public void batchDelete(List<Long> ids) {
    // ……前置校验：租户身份、入参非空、设置存在性、无进行中任务、无已发送报核数据（海关侧已留档，删除会破坏对账链路）

    // 1. 设置与参与清单逻辑删（deleted + deletedTime，唯一键含 deletedTime 支持删后重建）
    writeoffSettingRepository.update(null, Wrappers.<WriteoffSetting>lambdaUpdate()
            .in(WriteoffSetting::getId, ids)
            .set(WriteoffSetting::getDeleted, 1)
            .set(WriteoffSetting::getDeletedTime, now));

    // 2. 结果表物理删（实体无 @TableLogic）：先查表头，子表按 headId 级联
    List<Long> headIds = writeoffBalanceHeadRepository.lambdaQuery()
            .select(WriteoffBalanceHead::getId)
            .in(WriteoffBalanceHead::getSettingId, ids)
            .list()
            .stream().map(WriteoffBalanceHead::getId).toList();
    // ……子表删除及后续步骤（报核契约表物理删、关联异步任务逻辑删、删除留痕）同此格式
}
```

## 9. 错误码

- 结构：9 位整数 = 项目码 `118` + 3 位模块码 + 3 位异常码；异常序号取码段内未占用值。
- 统一登记 `model/ErrorMessageEnum.java`（实现 `IErrorCode`），业务代码只引用枚举常量。
- 新增前先检索现有枚举确认码段归属与占用——注意存在 `2075` 十位历史扩展段、多业务共享前缀的情况；确认后在同枚举新增 `枚举名(错误码, "中文提示")`。
- 已对外使用的编码不改语义，废弃编号保留不回收。
- 响应由框架统一返回 `R.fail(code, msg)`；开放接口鉴权失败走专门处理器返回 HTTP 403。

| 模块码 | 业务 | 错误码前缀 |
| --- | --- | --- |
| 000 | 公共（部门、签名） | `118000xxx` |
| 001 | 用户与贸易校验 | `118001xxx` |
| 002 | 账册、导入、商品查询 | `118002xxx` |
| 007 | 料号项号归并 | `118007xxx` |
| 008 | 企业 BOM | `118008xxx` |
| 009 | BOM 单耗绑定 | `118009xxx` |
| 016 | 基础数据同步 | `118016xxx` |
| 017 | 核注清单、核销、异步任务 | `118017xxx` |
| 018 | EMS 报核 | `118018xxx` |
| 200 | 企业与租户 | `118200xxx` |
| 201 | 角色 | `118201xxx` |
| 202 | 认证登录 | `118202xxx` |
| 203 | 菜单与权限 | `118203xxx` |
| 204 | 审计日志 | `118204xxx` |
| 205 | 预警配置 | `118205xxx` |
| 206 | 消息中心 | `118206xxx` |
| 207 | 工作流与授权 | `118207xxx` |
| 2075 | 工单引擎（历史段） | `1182075xxx` |
| 208 | 接口中心 | `118208xxx` |

## 10. 构建与打包

- `spring-boot-maven-plugin` **只**声明在两个可执行模块：`hmg-cms-customer-service` 显式声明版本（与 hmg-common 的 `spring-boot.version` 一致），`hmg-cms-customer-job` 使用 `${spring-boot.version}`；父 pom 的 `<build><plugins>` 不声明该插件，API 模块保持普通 JAR。
- 测试执行插件需支持项目使用的 JUnit 版本，插件声明与版本从 POM 核对。
