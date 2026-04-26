# AutoEBlabel 整改路线图

## 总体目标

将 AutoEBlabel 从“逐个配电箱 JSON 生成 DXF”升级为：

```text
设计师填写工程输入
  -> 全项目配电拓扑
  -> 自底向上负荷汇总
  -> 自顶向下约束传播
  -> 自动选型 + 人工覆盖 + 工程校核
  -> DXF / Excel / report 输出
```

核心依据为项目审查结论和 `修改方案01.md`。

## 阶段 0：基线整理

周期：1-2 天

目标：先让项目可控，避免后续重构时失去基准。

交付物：

- 增加 `.gitignore`，排除 `__pycache__`、`.pytest_cache`、`tmp`、临时输出。
- 明确示例输出是否作为测试基准保留。
- 修正 `requirements.txt` / `requirements-gui.txt`，声明 `PySide6`。
- 修复测试临时目录问题，保证 `python -m pytest tests/ -q` 能在正常环境跑通。
- 建立并维护整改文档。

验收标准：

```text
测试可稳定运行
项目目录干净
依赖安装路径清楚
```

## 阶段 1：数据模型升级

周期：3-5 天

目标：把“设计师输入容量”正式纳入模型。

核心改动：

- 引入 `design_load_kw`。
- 引入 `design_capacity_kw`。
- 引入 `capacity_mode`。
- 引入 `reserve_factor`。
- 引入 `adopted_load_kw`。
- 引入 `downstream_load_kw`。
- 新增 `Feeder` 模型。
- 保留 `Reference`，但只作为旧数据兼容或图纸引用，不再作为核心工程依赖。
- 修改示例项目数据，增加中间箱、末端箱、馈线关系。

建议新增文件：

```text
src/project_graph.py
src/project_validator.py
```

验收标准：

```text
可以加载多个 panel
可以识别 feeder -> target_panel
可以校验 target_panel 不存在、重复 ID、循环供电
旧 circuit 数据可兼容读取
```

## 阶段 2：全项目拓扑与计算顺序 ✅ 基本完成

周期：3-5 天

目标：停止按单个 panel 孤立计算，改成全项目图模型。

完成状态：2026-04-26 已基本完成，接口已按后续多干线系统要求预留。

核心改动：

- `orchestrator.py` 改为一次性加载全部系统。
- `ModelBuilder` 不再自动读取 `ref_file`。
- `ProjectGraph` 统一管理系统关系。
- 拓扑排序分两种：
  - 自底向上：负荷汇总。
  - 自顶向下：约束传播。

建议新增：

```text
src/load_aggregator.py
src/constraint_propagator.py
```

已完成补充：

- `load_aggregator.py` 实现自底向上负荷汇总。
- `constraint_propagator.py` 实现自顶向下约束传播。
- `ProjectGraph.get_roots()` 支持多个根节点，不假设单棵树。
- `Panel.system_id` 和 `Feeder.target_system` 已预留，默认 `DEFAULT`。
- `project.json` 的 `systems[]` 支持 `system_id`。
- `ProjectGraph.distribution_systems` 已预留读取。
- `report` 结构支持 `roots: []`，不写死单个 `root_panel`。

验收标准：

```text
末端回路负荷可汇总到末端箱
末端箱可通过 feeder 汇总到中间箱
中间箱可继续汇总到总配
循环供电会被阻止
```

后续补充项：

```text
distribution_systems 完整建模
按 system_id 分组展示和计算规则配置
跨系统 feeder 规则校验
多干线系统独立约束传播策略
```

## 阶段 3：选型与校核重构

周期：5-7 天

目标：把负荷计算、设备选型、工程校核拆清楚。

核心改动：

- 从 `load_calculator.py` 拆出：
  - `device_selector.py`
  - `engineering_checker.py`
- 修正断路器选型问题：
  - 无满足 `In` 时不能选择最小规格。
  - 三步校验不通过必须进入 warning/error。
- 修正电缆选型问题：
  - 压降校验应选择满足条件的最小截面。
  - 载流量约束和压降约束取更大截面。
- 增加校核项：
  - `In >= Ic`
  - `Icu >= Ik`
  - 灵敏度
  - 电缆载流量
  - 电压降
  - 上下级选择性，先做基础版

验收标准：

```text
自动选型结果可解释
手动覆盖后仍重新校核
不合格结果进入 report
极端负荷不会给出危险偏小选型
```

## 阶段 4：人工覆盖规则重做

周期：3-4 天

目标：明确自动结果、人工覆盖、最终结果三者关系。

核心改动：

- `parameter_overrides` 只保存设备选型和计算参数覆盖。
- 容量类字段不进入 `parameter_overrides`。
- 计算流程改为：

```text
design input -> auto_result -> manual_override -> final_result -> checks
```

- 报告中同时展示：
  - 自动断路器
  - 自动电缆
  - 手动断路器
  - 手动电缆
  - 最终采用值
  - 校核结论

验收标准：

```text
手动选型不会丢失
手动选型不合格会提示风险
容量修改只发生在 systems/*.json
```

## 阶段 5：报告体系升级

周期：2-4 天

目标：让 `report.json` 从“生成状态”升级为“工程审查报告”。

报告应包含：

```text
项目总体状态
每个配电箱总负荷
每条 circuit / feeder 的容量来源
自动选型
最终选型
校核结果
warning/error 列表
所需 CAD 块清单
```

示例重点字段：

```json
{
  "id": "F-AL-1",
  "type": "feeder",
  "target_panel": "AL-1",
  "downstream_load_kw": 22.3,
  "declared_capacity_kw": 30.0,
  "capacity_mode": "max",
  "adopted_load_kw": 30.0,
  "auto_breaker": "NSX100N/63A",
  "final_breaker": "NSX100N/63A",
  "checks": []
}
```

验收标准：

```text
设计师能看懂容量为什么这样取
能定位每个 warning/error 来源
Excel 和 DXF 使用同一套 final_result
```

## 阶段 6：UI 重构

周期：7-10 天

目标：UI 从“断路器/电缆编辑器”升级为“工程出线表编辑器”。

左侧：

```text
配电系统树
总配 -> 中间箱 -> 末端箱 -> 回路
```

右侧末端箱表格：

```text
回路编号 | 类型 | 设计容量kW | 相位 | 需用系数 | 功率因数 | 计算电流 | 自动开关 | 自动电缆 | 校核
```

右侧中间箱表格：

```text
出线编号 | 类型 | 目标配电箱 | 设计容量kW | 下级汇总kW | 采用容量kW | 容量模式 | 自动开关 | 自动电缆 | 校核
```

必须修复当前 UI 问题：

- 表格列数和表头不一致。
- 电缆列索引错误。
- 备注列索引错误。
- 添加引用下级箱逻辑错误。
- 重算后 `dataclasses.asdict` 污染 JSON。
- GUI 不能直接把断路器/电缆写入系统 JSON。

验收标准：

```text
设计师可以编辑容量和供电关系
人工覆盖写入 parameter_overrides
系统 JSON 不写入运行态字段
UI 中可看到自动值、最终值、校核状态
```

## 阶段 7：DXF / Excel 输出适配

周期：3-5 天

目标：输出层只消费最终工程结果，不参与计算决策。

核心改动：

- DXF 渲染读取 `final_result`。
- Excel 导出包含：
  - 设计容量
  - 下级汇总容量
  - 采用容量
  - 自动选型
  - 最终选型
  - 校核结果
- DXF 中 `feeder` 和 `circuit` 用不同块或不同标注方式。
- XData 中写入稳定 ID 和版本，不写业务计算主数据。

验收标准：

```text
DXF / Excel / report 三者结果一致
重新生成不会破坏用户 CAD 标注
feeder 与 circuit 在图纸上表达清楚
```

## 推荐优先级

先做：

```text
阶段 0
阶段 1
阶段 2
阶段 3
阶段 5
```

后做：

```text
阶段 4
阶段 6
阶段 7
```

原因是 UI 和出图都依赖底层工程模型。现在直接修 UI，会继续围绕旧模型打补丁，收益不高。

## 最小可交付版本 MVP

如果要尽快看到成果，MVP 范围建议定为：

```text
1. 支持 Panel / Circuit / Feeder
2. 支持 design_load_kw / design_capacity_kw / capacity_mode=max
3. 支持全项目拓扑排序
4. 支持自底向上负荷汇总
5. 支持自动断路器/电缆选型
6. 支持 report 展示容量来源
7. 暂时不重做完整 GUI，只保证 CLI 跑通
```

MVP 完成后，项目工程骨架即基本正确，后续 UI 和 DXF 才有稳定基础。
