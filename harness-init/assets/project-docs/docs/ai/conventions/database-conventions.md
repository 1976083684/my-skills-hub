# 数据库规范

## 审计字段（所有业务表必须包含）

| 字段 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| id | bigint | 自增/雪花 ID | 主键 |
| deleted | tinyint | 0 | 软删除：0 正常 1 删除（**禁止物理删除**） |
| create_time | datetime | CURRENT_TIMESTAMP | 创建时间 |
| update_time | datetime | CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP | 更新时间 |
| create_by | varchar(64) | '' | 创建人账号/ID |
| update_by | varchar(64) | '' | 更新人账号/ID |

- 新增表必须包含以上字段并**补齐 comment**；表与所有字段均必须有 comment。
- 对应实体继承 `com.hmg.common.mybatis.core.domain.BaseEntity`（hmg-mybatis 提供）。

## 软删除查询口径

- MyBatis-Plus：框架自动追加 deleted 条件，查询代码不重复写。
- MyBatis XML：**必须显式写 `deleted = 0`** 过滤。

## SQL 编写与索引

- 禁止 `SELECT *`，显式列出所需字段；`update`/`delete` 必须带 WHERE 条件，大批量更新分批处理。
- 禁止对索引列做函数或隐式类型转换（如 `WHERE DATE(create_time) = ...`）。
- 前缀通配模糊查询（`like '%xx'`）不走索引，高频查询条件避免使用。
- 金额字段用 decimal/number，禁止 float/double。
- 联合索引遵循最左前缀原则，不建被联合索引覆盖的冗余单列索引；索引方案随 DDL 一并交付并在目标库验证（核对清单待确认）。

## SQL 交付流程

- 涉及 SQL 变更：提供 **ddl** 和 **dml** 两个文件，按版本/任务命名，放在 `sql/` 目录对应任务子目录。
- SQL 任务目录及执行顺序按实际 sql/ 内容和已有执行索引查阅。
- 新任务建目录时按 `编号-任务名` 延续，并把执行顺序登记进 `sql/00-执行顺序.md`（惯例，待确认严格度）。

## 数据源与方言

- 动态数据源（druid），当前仅 `master`。dev/local 用 MySQL 驱动；生产目标 OceanBase（Oracle 兼容模式），生产连接配置在 Nacos，不入库。
- 分页/方言以 MyBatis-Plus 配置及目标数据库为准。
- DDL 编写需兼容 OceanBase Oracle 模式与 MySQL 的差异（如 `SELECT 1 FROM DUAL` 校验语句），发布前在目标库验证（待确认具体核对清单）。
