<!-- 填写规则（生成报告时移除此说明）：
仅在本次已选择审查报告时使用；先取得真实审查发现，再整理结构地图、逐功能结论、当前及已关闭问题，不能凭实现清单推定通过。
身份、基线、范围、文件和行号必须可核对；同根因合并，已关闭问题保留修复与复验依据。
未独立审查不得填独立通过；尚未覆盖或未验证的内容说明限制。评分只采用用户或项目明确的规则，无依据时填未评分。
-->

# {{模块或功能名称}}审查结果报告

| 项目 | 内容 |
| --- | --- |
| 模块名称 | {{模块或功能名称}} |
| 审查基线 | {{commit 或工作区指纹}}，{{N}} 文件 / {{+M 行}} |
| 审查人 | {{主 Agent 角色及任务标识}} |
| 独立复核人 | {{独立审查 Agent 角色及任务标识；未独立审查时填「未独立复核」并说明原因}} |
| 审查方式 | {{静态审查 / 已执行构建 / 已执行接口验证，按实际填写}} |
| 文档版本 | V1.0 |
| 编制日期 | {{YYYY-MM-DD}} |
| 文档状态 | 草稿 / 审查中 / 评审中 / 已确认，按实际选择一项 |

<table style="width:185px;border-collapse:collapse;font-size:14px;line-height:1.5;margin:16px 0;">
<thead><tr style="background:#f0f0f0;border-bottom:2px solid #bdbdbd;"><th style="border:1px solid #d9d9d9;height:46px;padding:0 14px;text-align:left;vertical-align:middle;white-space:nowrap;">📋 功能</th><th style="border:1px solid #d9d9d9;height:46px;padding:0 18px;text-align:center;vertical-align:middle;white-space:nowrap;">{{功能总数}}</th></tr></thead>
<tbody>
<tr><td style="border:1px solid #d9d9d9;height:46px;padding:0 14px;text-align:left;vertical-align:middle;white-space:nowrap;">✅ 通过</td><td style="border:1px solid #d9d9d9;height:46px;padding:0 18px;text-align:center;vertical-align:middle;white-space:nowrap;">{{通过数}}</td></tr>
<tr><td style="border:1px solid #d9d9d9;height:46px;padding:0 14px;text-align:left;vertical-align:middle;white-space:nowrap;">⚠️ 未独立审查</td><td style="border:1px solid #d9d9d9;height:46px;padding:0 18px;text-align:center;vertical-align:middle;white-space:nowrap;">{{未独立审查数}}</td></tr>
<tr><td style="border:1px solid #d9d9d9;height:46px;padding:0 14px;text-align:left;vertical-align:middle;white-space:nowrap;">⬜ 未审查</td><td style="border:1px solid #d9d9d9;height:46px;padding:0 18px;text-align:center;vertical-align:middle;white-space:nowrap;">{{未审查数}}</td></tr>
<tr><td style="border:1px solid #d9d9d9;height:46px;padding:0 14px;text-align:left;vertical-align:middle;white-space:nowrap;">🟥 错误</td><td style="border:1px solid #d9d9d9;height:46px;padding:0 18px;text-align:center;vertical-align:middle;white-space:nowrap;">{{当前错误数}}</td></tr>
<tr><td style="border:1px solid #d9d9d9;height:46px;padding:0 14px;text-align:left;vertical-align:middle;white-space:nowrap;">🟧 警告</td><td style="border:1px solid #d9d9d9;height:46px;padding:0 18px;text-align:center;vertical-align:middle;white-space:nowrap;">{{当前警告数}}</td></tr>
<tr><td style="border:1px solid #d9d9d9;height:46px;padding:0 14px;text-align:left;vertical-align:middle;white-space:nowrap;">🟦 建议</td><td style="border:1px solid #d9d9d9;height:46px;padding:0 18px;text-align:center;vertical-align:middle;white-space:nowrap;">{{当前建议数}}</td></tr>
<tr><td style="border:1px solid #d9d9d9;height:46px;padding:0 14px;text-align:left;vertical-align:middle;white-space:nowrap;">🗂 已关闭</td><td style="border:1px solid #d9d9d9;height:46px;padding:0 18px;text-align:center;vertical-align:middle;white-space:nowrap;">{{已关闭历史数}}</td></tr>
<tr><td style="border:1px solid #d9d9d9;height:46px;padding:0 14px;text-align:left;vertical-align:middle;white-space:nowrap;">⭐ 得分</td><td style="border:1px solid #d9d9d9;height:46px;padding:0 18px;text-align:center;vertical-align:middle;white-space:nowrap;">{{得分/未评分}}</td></tr>
</tbody>
</table>

{{一句话说明当前结论：几项功能、几项通过、几项未独立审查、几项存在未关闭问题，以及主要限制。得分的评估对象（代码质量 / 测试与证据充分性）在本节或第四节写明，测试证据充分性评分不得表述为代码质量得分。}}

## 一、代码结构地图

本次功能共涉及 **{{N}} 个文件**（新增 {{a}} / 修改 {{b}} / 测试 {{c}} / SQL {{d}}），结构如下。

```
{{按实际目录绘制，格式示例：}}

{{顶级模块}}                                   {{该模块文件数}}
└── {{目录}}/
    ├── {{子目录}}/                  {{数量}}   # {{该组文件的职责，一句话}}
    └── {{子目录}}/                  {{数量}}   # {{该组文件的职责，一句话}}
```

### 核心文件职责

| 文件 | 职责 |
| --- | --- |
| `{{类名}}` | {{该文件做什么，一句话，不写实现细节}} |

> 绘制要求：数据以本轮变更清单和实际文件扫描为准，不得只依赖 `git diff`（测试源码、未跟踪的 SQL 等不会出现在 diff 中），不得凭记忆罗列文件名。同质批量文件按目录聚合为一行并标注数量（如 8 个实体、15 个请求 DTO、11 个测试类）；有独立职责的文件逐个列入「核心文件职责」。变更文件少于 10 个且仅涉及单一模块时，本节可省略并在审查结论中说明。

## 二、功能审查结论

| 编号 | 功能 | 实现内容 | 审查结论 | 证据 |
| --- | --- | --- | --- | --- |
| F01 | {{功能名称}} | {{具体业务操作、输入输出或规则，一句话}} | {{✅通过 / ⚠️未独立审查 / 🟥有问题 / ⬜未审查}} | {{审查覆盖的文件、测试类及用例编号}} |

> 结论口径：✅通过＝已独立审查且无未关闭问题、有可核对证据；⚠️未独立审查＝实现方与审查方相同或未安排独立审查；🟥有问题＝存在未关闭错误或警告；⬜未审查＝本轮未覆盖。四项内部编号与已有 progress.md、已选测试结果报告保持一致。

## 三、问题清单

### 1. 当前未关闭问题

{{有未关闭问题时，按功能归组展开；无则写「本轮已审范围内无未关闭错误、警告或建议」。}}

#### F01 {{存在未关闭问题的功能名称}}

##### 📄 `{{实际文件路径}}`

1. **{{🟥错误 / 🟧警告 / 🟦建议}} · {{类别}} · R01 · {{状态}}**　{{问题及触发条件，说明对该功能的影响。}}

   涉及位置为 `{{真实行号或方法名}}`。{{证据及判断依据。}}

   {{具体修复建议；已有修复时说明处理及复验证据。}}

{{类别取 review.md 定义：security / bug / performance / database / transaction / concurrency / logging / exception / maintainability / code-style。同根因合并为一条，跨功能关联引用原编号。Warning 每文件最多 5 条、Info 每文件最多 3 条，Error 全部输出。}}

### 2. 已关闭历史问题

{{按功能或编号一行一条列出本轮曾发现并已关闭的问题，保留关闭依据；无历史问题写「本轮无已关闭历史问题」。}}

| 编号 | 级别 | 类别 | 功能 | 原问题 | 修复与复验 | 状态 |
| --- | --- | --- | --- | --- | --- | --- |
| R01 | {{🟥/🟧/🟦}} | {{类别}} | F01 | {{原问题及触发条件}} | {{修复方式与复验证据}} | 已关闭 |

## 四、审查范围与限制

| 项 | 内容 |
| --- | --- |
| 审查基线 | {{commit、工作区指纹或未提交差异说明}} |
| 已审范围 | {{按模块统计：主源码 N、Mapper XML N、XSD N、SQL N、测试源码 N}} |
| 未独立审查 | {{功能编号、原因及补充复核安排}} |
| 未覆盖项 | {{未执行的环境、接口或数据范围及原因}} |
| 不检查项 | {{按 review.md「不检查项」主动排除的内容；无则写「按项目规范执行」}} |
| 分歧及裁决 | {{多 Agent 意见分歧、裁决依据及结论；无则写「本轮无分歧」}} |

## 五、评分

<填写评分规则来源、逐项依据与计算式；评估对象须写明是代码质量还是测试与证据充分性。没有规则、证据不足或尚未评估时标「未评分」并说明原因。>

## 六、人工验收建议

| 操作 | 前置条件及数据 | 预期结果 | 人工实际结果 |
| --- | --- | --- | --- |
| {{验收重点，优先覆盖未独立审查和未覆盖项}} | {{数据、环境或账号要求}} | {{可观察结果}} | 待验收 |

## 七、文件目录与证据索引

> 保存布局遵循本技能的产物约定或用户指定位置。按下表逐行登记实际存在的文件与目录，仅在确有任务记录时添加其索引。每条证据须真实存在且内容能支撑对应结论，不得引用空文件。

| 文件或目录 | 用途 | 对应功能或用例 |
| --- | --- | --- |
| `<本报告实际路径>` | 最终审查结果报告 | 本次任务 |
| `<实际证据文件或目录路径>` | <实际用途> | 对应 F01 / R01 |
| `<实际证据文件或目录路径>` | <实际用途> | 对应功能或用例 |
