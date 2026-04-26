# INTEGRATION_README - AutoEBlabel 集成说明

> 版本：2026-04-26
> 读者：AI-1（负荷计算）、AI-2（设备选型/校核）、AI-3（报告/覆盖）
> 本文档只读不改代码，记录当前集成状态、契约与断点。

---

## 1. 程序入口

### run.py
- 定位项目路径 `examples/sample_project`
- 调用 `orchestrator.run_generation(project_path, output_dir)`
- 仅作 CLI 入口壳，不包含业务逻辑

### orchestrator.py
主控编排，当前流程（版本 2.0）：

| 步骤 | 内容 | 调用模块 |
|------|------|----------|
| 1 | 加载项目元信息 `project.json` | `data_loader.load_project` |
| 2 | 加载 4 个配置文件（layout/fm/calc/routing） | `data_loader.load_config` |
| 3 | 构建 `ProjectGraph`，一次性加载全项目 | `project_graph.ProjectGraph` |
| 4 | 校验设计输入 | `project_validator.ProjectValidator` |
| 5 | 自底向上负荷汇总 | `load_aggregator.aggregate` |
| 6 | 自顶向下约束传播 | `constraint_propagator.propagate` |
| 7 | 逐个配电箱：选型 → 约束 → 映射 → 布局 → 路由 → 渲染 | `_process_panel` |
| 8 | 写入 `report.json`（手写简单版，非 report_builder） | 内联 JSON |

**关键问题**：步骤 7 调用的 `_select_devices_for_panel` 仍写旧字段（`breaker_model`/`cable`），未写入 `auto_*`/`final_*` 新契约字段。

---

## 2. 核心数据模型

定义在 `src/model_builder.py`，全部为 `@dataclass`。

### Node（基类）
- `id`, `type`（NodeType 枚举）, `parent_id`, `children`
- `x`, `y`, `width`, `height`（布局后填充）
- `ports: List[Port]`（连接端口）

### Panel（配电箱）
- 输入：`incomer_rating`, `total_load`（引擎计算后填充）, `system_id`
- 旧字段：`calculated: Dict`（存储 `_calculated` 内容）, `incomer_override: Dict`
- **新契约字段（阶段4）**：
  - `auto_incomer_breaker: Dict` — 自动选型断路器
  - `auto_incomer_cable: Dict` — 自动选型电缆
  - `manual_incomer_override: Dict` — 人工覆盖
  - `final_incomer_breaker: Dict` — 最终断路器
  - `final_incomer_cable: Dict` — 最终电缆

### Circuit（末端回路）
- 输入：`design_load_kw`, `category`, `phase`, `demand_factor`, `power_factor`, `cable_length_m`（默认 20m）
- 计算：`adopted_load_kw = design_load_kw * demand_factor`
- 旧字段：`breaker_model`, `breaker_In/Icu/Iop`, `cable`, `verification_result`
- **新契约字段（阶段4）**：
  - `auto_breaker: Dict`, `auto_cable: Dict`
  - `manual_override: Dict`
  - `final_breaker: Dict`, `final_cable: Dict`

### Feeder（馈线回路）
- 输入：`target_panel`, `design_capacity_kw`, `capacity_mode`（calculated/declared/max/reserve）, `reserve_factor`
- 计算：`downstream_load_kw`（取目标箱 total_load）, `declared_capacity_kw`, `adopted_load_kw`（按 capacity_mode 算）
- **断点**：`Feeder` 模型**缺少 `cable_length_m` 字段**（Circuit 有，Feeder 没有，选型时默认 20m）
- 旧字段：`breaker_model`, `breaker_In/Icu/Iop`, `cable`, `verification_result`
- **新契约字段（阶段4）**：
  - `auto_breaker: Dict`, `auto_cable: Dict`
  - `manual_override: Dict`
  - `final_breaker: Dict`, `final_cable: Dict`

### Spare（备用回路）
- 输入：`design_capacity_kw`, `phase`
- 无选型字段，仅参与负荷汇总（`adopted_load_kw = design_capacity_kw`）

### Reference（兼容旧数据）
- `ref_system_id`, `ref_file`, `referenced_panel`, `aggregated_load`
- 新阶段请用 Feeder 替代

### ProjectGraph（全项目拓扑）
定义在 `src/project_graph.py`：
- `panels: Dict[panel_id, Panel]`
- `feeders: Dict[feeder_id, Feeder]`
- `panel_children: Dict[panel_id, List[str]]` — 下游 panel id 列表
- `panel_parents: Dict[panel_id, List[str]]` — 上游 panel id 列表
- 方法：
  - `load()` — 两遍加载（先所有 panel，再建 feeder 拓扑）
  - `topological_sort_bottom_up()` — 自底向上（负荷汇总用）
  - `topological_sort_top_down()` — 自顶向下（约束传播用）
  - `has_cycle()` — 循环供电检测
  - `get_roots()` — 获取根节点（入度为 0）

---

## 3. 当前计算链路

### 3.1 JSON 加载
- `data_loader.load_project(path)` → 读 `project.json`，返回 dict
- `data_loader.load_system(path)` → 读单个系统 JSON
- `data_loader.load_parameter_overrides(panel_id, path)` → 读 `parameter_overrides/overrides_{panel_id}.json`
- `ModelBuilder.from_json(data, project_root, panel_cache)` → 递归构建 Node 树

### 3.2 负荷计算
- 模块：`src/load_aggregator.py`（阶段2，已重构）
- 流程：按 `bottom_up` 顺序，递归处理每个 Panel：
  - **Circuit**：`adopted_load_kw = design_load_kw * demand_factor`（demand_factor 未设置时从 calc_config 取默认值）
  - **Feeder**：`downstream_load_kw = target_panel.total_load`，`adopted_load_kw` 按 `capacity_mode` 计算
  - **Spare**：`adopted_load_kw = design_capacity_kw`
  - **Panel**：`total_load = sum(children.adopted_load_kw)`
- 结果写入节点的 `adopted_load_kw` / Panel 的 `total_load` 和 `calculated` 字典

### 3.3 设备选型
- **当前位置**：`orchestrator._select_devices_for_panel`（尚未拆分为独立模块）
- 调用 `library_loader.select_breaker_with_verification` 和 `select_cable_with_verification`
- **旧逻辑**：直接写 `circuit.breaker_model` / `circuit.cable`（旧字段）
- **未做**：写入 `auto_breaker` / `auto_cable` / `final_breaker` / `final_cable`（新契约）

### 3.4 参数覆盖
- 模块：`src/parameter_overrides.py`
- `apply_parameter_overrides(model, overrides)`：
  - 读取 `overrides.json` 中的 `overrides` 字典
  - 过滤容量字段（禁止覆盖 `design_load_kw`、`adopted_load_kw` 等）
  - 将设备覆盖写入节点的 `manual_override` 字典（新契约）
  - 进线覆盖写入 `panel.manual_incomer_override`
  - 同时同步到旧字段 `panel.incomer_override`（兼容）

### 3.5 校核
- 当前仅在 `library_loader.py` 的 `select_breaker_with_verification` 和 `select_cable_with_verification` 中做：
  - 断路器三步校验（In ≥ Ic×安全系数 → Icu ≥ Ik → 灵敏度）
  - 电缆双重约束（载流量 ≥ In → 压降 ≤ 限值）
  - 结果写入 `verification_result` 字典（旧字段）
- **未做**：将校验结果写入 `checks` 数组（新契约）

### 3.6 报告输出
- **当前**：`orchestrator.run_generation` 内联手写 `report.json`，仅含 `version`、`project_name`、`roots`、`generated_systems`（简单状态）
- **新契约**：`src/report_builder.py` 的 `build_project_report()` 可生成完整 Project Report（含 systems[].children[].checks 等）
- **断点**：orchestrator 未调用 `report_builder`，仍用手写简单版

---

## 4. 新冻结契约

定义在 `src/result_schema.py`（冻结版 2026-04-26），三方（AI-1/2/3）必须共同遵守。

### 4.1 三个结果结构

#### Design Node Result（Circuit / Feeder / Spare）
```python
{
    "node_id": "C1",
    "node_type": "circuit",
    # 设计输入
    "design_load_kw": 5.0,          # Circuit: design_load_kw; Feeder: design_capacity_kw
    "demand_factor": 0.8,            # 仅 Circuit
    "power_factor": 0.9,             # 仅 Circuit
    # 负荷汇总结果
    "downstream_load_kw": 0.0,       # 仅 Feeder
    "declared_capacity_kw": 0.0,     # 仅 Feeder
    "adopted_load_kw": 4.0,
    # 自动选型
    "auto_breaker": {"model": "...", "In": 63.0, "Icu": 25.0, "Iop": 630.0, "selection_reason": "..."},
    "auto_cable": {"model": "...", "section_mm2": 16.0, "selection_reason": "..."},
    # 人工覆盖
    "manual_override": {"breaker_model": "...", "cable": "...", "override_source": "..."},
    # 最终结果
    "final_breaker": {"model": "...", "In": 80.0, "Icu": 25.0, "Iop": 800.0},
    "final_cable": {"model": "...", "section_mm2": 25.0},
    "calculated_current_a": 12.3,
    # 校核
    "checks": [{"check_id": "...", "description": "...", "requirement": "...", "actual": "...", "passed": true}],
    "check_summary": {"all_passed": true, "error_count": 0, "warning_count": 0}
}
```

#### Panel Result（配电箱）
```python
{
    "panel_id": "AP-1",
    "system_id": "DEFAULT",
    "total_load_kw": 37.5,
    "incomer_current_a": 56.8,
    "auto_incomer_breaker": {"model": "...", "In": 160.0, "Icu": 35.0, "Iop": 1600.0},
    "auto_incomer_cable": {"model": "...", "section_mm2": 95.0},
    "manual_incomer_override": {"breaker_model": null, "cable": null},
    "final_incomer_breaker": {...},
    "final_incomer_cable": {...},
    "children": [Design Node Result, ...],
    "checks": [...],
    "check_summary": {...}
}
```

#### Project Report（整个项目）
```python
{
    "version": "2.0",
    "project_name": "示例项目",
    "generated_at": "2026-04-26T10:30:00",
    "roots": ["AP-1"],
    "distribution_systems": [{"id": "DEFAULT", "name": "...", "root_panels": ["AP-1"]}],
    "systems": [Panel Result 简化版...],
    "issues": [{"level": "error", "source": "...", "panel_id": "...", "message": "..."}],
    "summary": {"total_systems": 3, "success_count": 3, "failed_count": 0, "error_count": 0, "warning_count": 0},
    "required_blocks": ["panel_AP-1", "circuit_C1", ...]
}
```

### 4.2 字段分类

| 前缀/字段 | 含义 | 写入方 |
|-----------|------|--------|
| `auto_breaker` / `auto_cable` | 自动选型结果 | AI-2（设备选型） |
| `auto_incomer_breaker` / `auto_incomer_cable` | 进线自动选型 | AI-2 |
| `manual_override` / `manual_incomer_override` | 人工覆盖 | AI-3（parameter_overrides） |
| `final_breaker` / `final_cable` | 最终结果（auto 与 manual 合并） | AI-3（merge 逻辑） |
| `final_incomer_breaker` / `final_incomer_cable` | 进线最终结果 | AI-3 |
| `checks` / `check_summary` | 校核结果 | AI-2（engineering_checker） |
| `issues` / `summary` | 项目级问题汇总 | AI-3（report_builder） |

### 4.3 checks/report 来源

- **节点级 `checks`**：由 AI-2 的 `engineering_checker` 生成，写入每个节点的 `checks` 字段（新契约），格式为：
  ```python
  {"check_id": "breaker_Ic", "description": "...", "requirement": "In >= Ic", "actual": "...", "passed": true}
  ```
- **`check_summary`**：由 `report_builder._get_check_summary()` 汇总，或由 engineering_checker 直接提供
- **项目级 `issues`**：由 AI-3 的 `report_builder` 从 `ProjectValidator` 和 `engineering_checker.check_project_systems` 收集
- **`report_builder.py`** 已实现读取新字段的逻辑（`_get_breaker_summary_from_field`、`_get_cable_summary_from_field`、`_get_manual_override`、`_get_checks`），但当前 **orchestrator 未调用它**

---

## 5. 当前断点（集成阻塞项）

### 断点 1：orchestrator 还走旧逻辑
- **位置**：`orchestrator._select_devices_for_panel`（第 245 行）
- **问题**：选型结果直接写旧字段 `circuit.breaker_model` / `circuit.cable`，未写入新契约字段 `auto_breaker` / `auto_cable` / `final_breaker` / `final_cable`
- **影响**：AI-3 的 report_builder 读不到新字段，退回到 fallback（读旧字段）
- **修复方向**：将选型结果写入 `auto_breaker` / `auto_cable`，并由 AI-3 的 merge 逻辑生成 `final_*`；或直接在此生成 `final_*`

### 断点 2：Feeder 缺 cable_length_m
- **位置**：`model_builder.Feeder`（第 98-123 行）
- **问题**：`Feeder` 数据类**没有 `cable_length_m` 字段**，而 `Circuit` 有（默认 20m）
- **影响**：`orchestrator._select_feeder_devices` 中调用 `select_cable_with_verification` 时，传入 `feeder.cable_length_m if feeder.cable_length_m > 0 else 20.0`，但 `cable_length_m` 属性不存在会抛 AttributeError（实际运行时因 `hasattr` 检查可能不会报错，但逻辑错误）
- **修复方向**：在 `Feeder` 数据类中添加 `cable_length_m: float = 20.0`，并在 `ModelBuilder.from_json` 中读取 JSON 的 `cable_length_m` 字段

### 断点 3：AI-3 还读旧字段（report_builder 已支持新字段，但数据源未更新）
- **位置**：`report_builder.py` 已实现 `_get_breaker_summary_from_field` 等新字段读取逻辑，但：
  1. `orchestrator.run_generation` 未调用 `report_builder.build_project_report()`，仍用手写简单 report
  2. 即使调用了，`orchestrator._select_devices_for_panel` 没写新字段，`report_builder` 只能走 fallback
- **影响**：报告缺少 `checks`、`final_*` 等关键信息
- **修复方向**：
  1. AI-2 确保选型写新字段（`auto_*`）
  2. AI-3 在 `parameter_overrides` 后添加 merge 逻辑生成 `final_*`
  3. AI-3 修改 `orchestrator` 或提供新入口调用 `report_builder.build_project_report()`

### 断点 4：report_builder 没读真实 manual_override/final_*
- **位置**：`report_builder._build_panel_result`（第 157 行）
- **问题**：
  1. `final_incomer_breaker` 的读取逻辑中，如果新字段为空，会 fallback 到 `panel.calculated["incomer_breaker"]`（旧字段），但 `manual_incomer_override` 和 `final_incomer_*` 的真实合并逻辑未实现
  2. 设计节点的 `final_breaker` / `final_cable` 同理，仅从新字段读取，未做 auto + manual → final 的合并
- **影响**：即使 `manual_override` 有值，`final_*` 也不会反映覆盖结果
- **修复方向**：AI-3 实现 merge 函数：
  ```python
  def merge_to_final(auto_dict, manual_dict):
      """auto 与 manual 合并，manual 优先"""
      result = auto_dict.copy()
      if manual_dict:
          for k, v in manual_dict.items():
              if k not in ("override_source",) and v is not None:
                  result[k] = v
      return result
  ```

---

## 6. AI 分工与接口边界

| AI | 职责 | 输入 | 输出（写入的字段） |
|----|------|------|-------------------|
| AI-1 | 负荷计算与汇总 | JSON `design_load_kw`/`design_capacity_kw`、calc_config | `adopted_load_kw`、`downstream_load_kw`、`declared_capacity_kw`、`total_load` |
| AI-2 | 设备选型与校核 | `adopted_load_kw`、calc_config、library | `auto_breaker`/`auto_cable`（含 verification）、`checks` |
| AI-3 | 参数覆盖、最终合并、报告 | `auto_*`、`manual_override`（来自 overrides.json） | `final_*`、`manual_incomer_override`、`report.json` |

**禁止跨界**：
- AI-1 不写 `auto_*` / `final_*` / `checks`
- AI-2 不读 `manual_override`，不写 `final_*`
- AI-3 不修改 `adopted_load_kw` 等计算字段

---

## 7. 字段映射速查

| 旧字段（orchestrator 当前写） | 新契约字段（result_schema.py） |
|-------------------------------|-------------------------------|
| `circuit.breaker_model` | `auto_breaker.model` |
| `circuit.breaker_In` | `auto_breaker.In` |
| `circuit.cable` | `auto_cable.model` |
| `circuit.verification_result` | `auto_breaker.verification` / `auto_cable.verification` |
| `feeder.breaker_model` | `auto_breaker.model` |
| `panel.calculated["incomer_breaker"]` | `auto_incomer_breaker.model` |
| `panel.calculated["total_load_kw"]` | `Panel Result.total_load_kw` |
| `panel.incomer_override` | `manual_incomer_override`（旧兼容字段） |
| `node.manual_override` | `Design Node Result.manual_override`（新字段，已支持） |

---

## 8. 测试状态

- 测试目录：`tests/`（103 个测试）
- 运行：`python -m pytest tests/ -v`
- 注意：部分测试可能依赖旧字段，迁移到新契约后需同步更新

---

**集成负责人备注**：本文档记录的是当前（2026-04-26）的实际状态。四个断点按优先级排序，建议 AI-2 先修断点 2（Feeder 缺 cable_length_m），再与 AI-3 协同修断点 1 和 3/4。
