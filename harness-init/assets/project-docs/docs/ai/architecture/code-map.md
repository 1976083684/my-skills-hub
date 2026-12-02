# 代码地图

核对日期 2026-11-27。按实际源码根与目录整理，树中展示稳定定位入口，不逐一列出业务类。

## hmg-cms-customer-api（接口契约模块）

源码位置为 `hmg-cms-customer-api/src/main/java/com/hmg/cms/customer/api/`。

```
com.hmg.cms.customer.api
├── feign/                 # 服务间 Feign 契约
└── model/                 # 跨模块请求、响应及共享类型
    ├── base/              # 通用分页与批量模型
    ├── ems121/            # EMS121 报文模型
    ├── enums/             # 共享枚举
    ├── openapi/           # 开放接口模型
    ├── protocol/          # 协议模型
    ├── req/               # 请求 DTO
    └── resp/              # 响应 DTO
```

## hmg-cms-customer-service（业务服务模块）

源码位置为 `hmg-cms-customer-service/src/main/java/com/hmg/cms/customer/service/`。根包放置 `Application.java` 及跨业务域的公共 Controller（用户、角色、租户、字典、导入导出、工作台等），业务子域入口在下列子包。

```
com.hmg.cms.customer.service
├── annotation/            # 自定义注解
├── config/                # 应用与集成配置
│   ├── basicdict/         # 基础字典配置
│   ├── emsreport/         # EMS 报表配置
│   ├── invtio/            # 核注清单配置
│   ├── nemsdeclare/       # 账册报核 配置
│   ├── openapi/           # 开放接口配置
│   ├── permission/        # 权限配置
│   └── tenant/            # 租户配置
├── controller/            # REST 请求入口
│   ├── async/             # 异步任务入口
│   ├── basicdict/         # 基础字典接口
│   ├── bom/               # BOM 接口
│   ├── internaldelivery/  # 内部交付接口
│   ├── inventory/         # 库存接口
│   ├── invtio/            # 核注清单接口
│   ├── nemsdcr/           # 账册报核数据 接口
│   ├── nemsdeclare/       # 账册报核 申报接口
│   ├── outsource/         # 外部委托接口
│   └── writeoff/          # 核销核算接口
├── convert/               # 实体、DTO 与文件模型转换
│   ├── basicdict/         # 基础字典转换
│   ├── dto/               # 通用 DTO 转换
│   ├── excel/             # Excel 模型转换
│   ├── internaldelivery/  # 内部交付转换
│   ├── invtio/            # 核注清单转换
│   ├── nemsdcr/           # 账册报核数据 转换
│   ├── nemsdeclare/       # NEMS 申报转换
│   └── writeoff/          # 核销核算转换
├── dao/                   # 持久化访问
│   ├── domain/            # 数据实体
│   ├── mapper/            # MyBatis Mapper
│   ├── repository/        # 数据访问封装
│   └── typehandler/       # MyBatis 类型处理
├── engine/                # 业务流程引擎
├── handler/               # 业务处理器与异常处理
├── model/                 # 业务模型与枚举（根包放 ErrorMessageEnum 等共享枚举）
│   ├── basicdict/         # 基础字典模型
│   └── invtio/            # 核注清单模型
├── service/               # 业务服务与集成处理
│   ├── async/             # 异步任务处理
│   ├── cache/             # 业务缓存
│   ├── common/            # 通用服务逻辑
│   ├── customer/          # 客户侧集成
│   ├── dict/              # 字典服务
│   ├── emsreport/         # EMS 报表服务
│   ├── excelimport/       # Excel 导入处理
│   ├── impl/              # 业务服务实现
│   │   ├── basicdict/     # 基础字典实现
│   │   ├── bomlink/       # BOM 关联实现
│   │   ├── enterprisebom/ # 企业 BOM 实现
│   │   ├── invtio/        # 核注清单实现
│   │   └── ledgerlink/    # 账册关联实现
│   ├── internaldelivery/  # 内部交付服务
│   ├── inventory/         # 库存服务
│   ├── mq/                # 消息处理
│   ├── nemsdcr/           # 账册报核数据 服务
│   ├── nemsdeclare/       # NEMS 申报服务
│   ├── outsource/         # 外部委托服务
│   └── writeoff/          # 核销核算服务
└── utils/                 # 通用工具
    └── migration/         # 迁移辅助工具
```

## 资源与 SQL

资源位置为 `hmg-cms-customer-service/src/main/resources/`。

```
resources
├── application*.yml       # 启动与 profile 配置
├── excel-template/        # Excel 模板
├── fonts/                 # 报表字体资源
├── mapper/                # MyBatis XML 映射
│   ├── attachment/        # 附件映射
│   ├── basicdict/         # 基础字典映射
│   ├── config/            # 配置映射
│   ├── dec/               # 申报映射
│   ├── invtio/            # 核注清单映射
│   ├── message/           # 消息映射
│   ├── system/            # 系统映射
│   ├── trace/             # 跟踪记录映射
│   └── writeoff/          # 核销核算映射
├── META-INF/              # Java 服务元数据
│   └── spring/            # Spring 自动配置元数据
└── xsd/                   # XML Schema
    ├── ems121/            # EMS121 报文结构
    └── wpr101/            # WPR101 报文结构
```

SQL 变更脚本位于 `sql/`，按任务子目录存放，执行顺序登记在 `sql/00-执行顺序.md`。

## hmg-cms-customer-job（调度模块）

源码位置为 `hmg-cms-customer-job/src/main/java/com/hmg/cms/customer/`。

```
com.hmg.cms.customer
├── Application.java       # Spring Boot 应用入口
├── config/                # 内部调度接口认证等配置
└── service/
    └── task/              # SnailJob 调度任务
```
