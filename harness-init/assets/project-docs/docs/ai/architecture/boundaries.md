# 系统架构与分层说明

依据根 POM、各模块 POM、配置及代表代码整理（核对日期 2026-11-27）。本文聚焦系统组成、技术架构和代码分层；目录定位见[代码地图](code-map.md)。

## 1. 系统整体形态

HMG CMS Customer 是 Maven 多模块后端项目：`api` 模块定义共享调用契约，`service` 模块承载业务服务，`job` 模块承载调度任务。Service 与 Job 分别打包运行；API 作为共享契约模块被运行模块依赖。

| 模块 | 产物形态 | 职责 |
| --- | --- | --- |
| `hmg-cms-customer-api` | JAR | Feign 接口及请求、响应模型 |
| `hmg-cms-customer-service` | 可执行 JAR | 客户侧业务接口与处理 |
| `hmg-cms-customer-job` | 可执行 JAR | SnailJob 调度入口 |

## 2. 技术架构

| 架构方面 | 项目采用的技术 | 用途 |
| --- | --- | --- |
| 语言与应用框架 | Java 17、Spring Boot 3 | 业务应用基础 |
| 服务调用 | Spring Cloud、OpenFeign | 服务间接口调用及契约复用 |
| 数据访问 | MyBatis-Plus、Mapper XML | 实体映射及查询实现 |
| 数据库 | OceanBase / MySQL | 按环境连接业务数据库 |
| 配置与发现 | Nacos | 服务注册发现及配置管理 |
| 构建 | Maven | 多模块构建与可执行包生成 |

## 3. 代码分层

| 层次 | 主要实现 | 职责 |
| --- | --- | --- |
| API 契约 | `hmg-cms-customer-api` | Feign、请求响应 DTO 和共享模型 |
| 请求入口 | Service 模块 `controller` | 接收 REST 请求并组织响应 |
| 业务处理 | `service`、`handler`、`engine` | 业务校验、编排及处理 |
| 数据访问 | `dao/repository`、`dao/mapper`、Mapper XML | 数据读写和查询 |
| 模型转换 | `convert` | 实体、DTO、Excel 等模型转换 |
| 调度入口 | Job 模块 `service/task` | 触发调度任务并汇报结果 |

- 依赖约束：Service 和 Job 可依赖 API 契约，API 不反向依赖业务实现；
- 分层调用：Controller → Service → Repository → Mapper，Convert 承载模型转换；
- 模块划分、技术选型变化时同步更新本节；依赖版本以各模块 POM 及父级为准，本节不记录具体版本号。