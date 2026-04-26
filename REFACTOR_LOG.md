# AutoEBlabel 整改日志

记录基于 `修改方案01.md` 和 `roadmap.md` 的整改进度。

## 阶段0：基线整理 ✅ 基本完成

**完成时间**: 2026-04-26
**状态**: 基本完成，测试验收待固化

### 完成项

1. **.gitignore** - 已创建
   - 排除 `__pycache__/`、`.pytest_cache/`、`tmp/`
   - 排除 `examples/sample_project/output/` 下生成文件
   - 排除 `.dxf`、`.xlsx`、`.json.bak` 等生成物
   - 保留 `output/.gitkeep` 维持目录结构

2. **示例输出** - 已清理
   - `examples/sample_project/output/` 加入 .gitignore
   - 清空现有输出文件，添加 `.gitkeep`

3. **依赖文件** - 已修正
   - `requirements.txt` 保持核心依赖（ezdxf、openpyxl、pytest）
   - 新建 `requirements-gui.txt` 声明 PySide6>=6.5

4. **测试配置** - 已添加
   - 新增 `pytest.ini`，固定缓存目录到项目内 `.pytest_cache`
   - 修复 `test_model_builder.py` 硬编码 `/tmp` 路径，改用 `tmp_path` fixture
   - `python -m pytest tests/ -q` → 103 passed

5. **清理验证** - 已执行
   - 清理遗留 `__pycache__/`、`.pytest_cache/`、`tmp/`
   - 确认 .gitignore 规则生效

### 待固化项（测试验收未完全通过）

- [ ] 需要在 CI/干净环境中验证 `python -m pytest tests/ -q` 稳定 103 passed
- [ ] 考虑添加 `conftest.py` 进一步固定测试环境（如默认 fixture 行为）

### 验收结果

| 标准 | 状态 |
|------|------|
| 测试可稳定运行 | ⚠️ 当前会话通过，待固化配置 |
| 项目目录干净 | ✅ .gitignore 已配置并验证 |
| 依赖安装路径清楚 | ✅ requirements.txt + requirements-gui.txt |

---

## 阶段1：数据模型升级 ✅ 完成

**完成时间**: 2026-04-26

### 完成项

1. **model_builder.py** - 模型升级
   - `NodeType` 新增 `FEEDER`、`SPARE`（保留 `REFERENCE` 兼容旧数据）
   - 新增 `Feeder` 数据类：`target_panel`、`design_capacity_kw`、`capacity_mode`、`reserve_factor`、`downstream_load_kw`、`adopted_load_kw`
   - `Circuit` 新增 `design_load_kw`（设计师输入），保留 `load` 兼容旧数据
   - 新增 `Spare` 数据类
   - `ModelBuilder.from_json` 支持新类型和字段

2. **src/project_graph.py** - 全项目供电拓扑
   - `ProjectGraph` 类：加载所有系统 JSON，构建 panel-feeder 拓扑
   - `topological_sort_bottom_up()`：自底向上排序（末端 → 总配）
   - `topological_sort_top_down()`：自顶向下排序（总配 → 末端）
   - `has_cycle()`：循环供电检测
   - `get_downstream_panels()` / `get_upstream_panels()`：查询上下游关系

3. **src/project_validator.py** - 工程校验
   - 重复 ID 校验
   - `target_panel` 存在性校验
   - 循环供电校验
   - 容量值合法性校验（非负）
   - `capacity_mode` 合法性校验
   - 相位合法性校验
   - feeder 必须设置 `target_panel` 校验

4. **示例项目数据** - 增加馈线关系
   - 修改 `panel_AL-1.json`：添加 `design_load_kw`
   - 修改 `panel_ALE-1.json`：添加 `design_load_kw`
   - 新增 `panel_AP-1.json`：中间配电箱，包含 feeder 指向 AL-1 和 ALE-1
   - 更新 `project.json`：包含 AP-1、AL-1、ALE-1 三个系统

5. **测试** - 119 passed
   - 新增 `tests/test_project_graph.py`：8 个测试
   - 新增 `tests/test_project_validator.py`：8 个测试
   - 新增 `tests/conftest.py`：固定临时目录到 `tests/.tmp/`
   - 新增 `tests/.tmp/` 目录，已加入 .gitignore
   - 原有 103 个测试全部通过

6. **相位校验** - 补充 3P
   - `VALID_PHASES` 新增 `"3P"`，支持动力回路

7. **ProjectGraph 一致性校验**
   - `load()` 中校验 `system.id` 与 `panel.id` 一致性
   - 不一致时输出 WARNING 日志

8. **阻止旧 orchestrator 错误计算**
   - `orchestrator.py` 新增 `_has_feeder_or_spare()` 检测
   - 遇到 feeder/spare 节点时返回 False，阻止后续错误计算
   - 在 report 中标记失败原因

### 验收结果

| 标准 | 状态 |
|------|------|
| 可加载多个 panel | ✅ AP-1、AL-1、ALE-1 |
| 可识别 feeder -> target_panel | ✅ F-AL-1 -> AL-1, F-ALE-1 -> ALE-1 |
| 可校验工程输入 | ✅ 重复ID、循环供电、非法容量等 |
| 旧 circuit 数据可兼容 | ✅ `load` 映射到 `design_load_kw` |
| 测试全部通过 | ✅ 119 passed |

---

## 阶段2：全项目拓扑与计算顺序 ✅ 基本完成

**完成时间**: 2026-04-26

### 完成项

1. **src/load_aggregator.py** - 自底向上负荷汇总
   - `aggregate(project_graph, calc_config)`：按 bottom_up 顺序汇总
   - `_aggregate_circuit()`：`design_load_kw * demand_factor -> adopted_load_kw`
   - `_aggregate_feeder()`：根据 `capacity_mode` 计算 `adopted_load_kw`
   - `_aggregate_panel()`：`sum(children.adopted_load_kw) -> panel.total_load_kw`

2. **src/constraint_propagator.py** - 自顶向下约束传播
   - `propagate(project_graph, calc_config)`：按 top_down 顺序传播
   - 支持多棵树的森林结构（多个独立配电系统）
   - 从根节点开始，向下传递：短路电流、上级保护器、电压降预算、选择性级别
   - 所有约束存储在 `node._constraint` 中

3. **orchestrator.py** - 使用 ProjectGraph 全项目计算
   - 一次性加载全项目：`graph = ProjectGraph(project_path); graph.load()`
   - 使用 `graph.get_roots()` 获取所有根节点（不假设单个 root）
   - report 结构支持 `roots: []` 而不是单个 `root_panel`
   - 对已构建的 panel 进行设备选型、布局、渲染

4. **model_builder.py** - 不再自动读取 ref_file
   - `ModelBuilder.from_json` 不再自动加载 `ref_file`
   - 由 `ProjectGraph` 统一管理引用关系

5. **接口预留（按用户要求）**
   - ✅ **ProjectGraph 不假设只有一个 root**：使用 `get_roots()` 返回所有入度为0的节点
   - ✅ **拓扑排序支持多个根节点**：`topological_sort_top_down()` 天然支持多根
   - ✅ **所有 panel 预留 system_id 字段**：默认 "DEFAULT"，支持多配电系统
   - ✅ **所有 feeder 预留 target_system 字段**：默认 "DEFAULT"
   - ✅ **report 支持 roots: []**：不再写死单个 root_panel
   - ✅ **constraint_propagator 支持多 root**：按 top_down_order 遍历所有 panel

6. **测试** - 119 passed
   - 修复 `test_build_reference_loads_panel_from_file`（阶段2不再自动加载 ref_file）
   - 原有 103 + project_graph 8 + project_validator 8 = 119 passed

### 接口预留详情

| 预留字段/接口 | 位置 | 用途 |
|------|------|------|
| `Panel.system_id` | model_builder.py | 所属配电系统，默认 "DEFAULT" |
| `Feeder.target_system` | model_builder.py | 目标配电系统，默认 "DEFAULT" |
| `ProjectGraph.get_roots()` | project_graph.py | 获取所有根节点（多棵树） |
| `ProjectGraph.distribution_systems` | project_graph.py | 读取 distribution_systems（预留） |
| `report["roots"]` | orchestrator.py | 支持多个根节点 |
| `for root in graph.get_roots()` | orchestrator.py | 不假设单个 root |

### 验收结果

| 标准 | 状态 |
|------|------|
| 自底向上负荷汇总 | ✅ load_aggregator 实现 |
| 自顶向下约束传播 | ✅ constraint_propagator 实现 |
| 拓扑排序支持多根 | ✅ top_down/bottom_up 均支持 |
| 不假设单个 root | ✅ 使用 get_roots() |
| 预留 system_id 字段 | ✅ Panel/Feeder 均已预留 |
| 测试全部通过 | ✅ 119 passed |

### 待后期补充（不阻塞当前进度）

- `distribution_systems` 完整支持（当前已预留读取）
- `validator` 增加跨系统引用规则
- 按 `system_id` 分组处理和展示
- 多干线系统的独立约束传播

---

## 接口冻结（阶段3/4/5 并行前）

**冻结时间**: 2026-04-26
**文件**: `src/result_schema.py`
**目的**: 阶段3（选型与校核）、阶段4（人工覆盖）、阶段5（报告体系）并行开发前，统一数据契约。

### 冻结的三个结构

1. **Design Node Result** — 每个出线节点（circuit/feeder/spare）
   - 设计输入: `node_id`, `node_type`, `design_load_kw/design_capacity_kw`, `demand_factor`, `power_factor`
   - 负荷汇总: `downstream_load_kw`, `declared_capacity_kw`, `adopted_load_kw`
   - 自动选型: `auto_breaker{...}`, `auto_cable{...}`
   - 人工覆盖: `manual_override{...}`（未覆盖则为 null）
   - 最终结果: `final_breaker{...}`, `final_cable{...}`, `calculated_current_a`
   - 工程校核: `checks[]`, `check_summary{}`

2. **Panel Result** — 每个配电箱
   - 基础: `panel_id`, `system_id`, `total_load_kw`, `incomer_current_a`
   - 进线选型: `auto_incomer_breaker{...}`, `auto_incomer_cable{...}`
   - 进线覆盖: `manual_incomer_override{...}`
   - 最终结果: `final_incomer_breaker{...}`, `final_incomer_cable{...}`
   - 子节点: `children[]`（Design Node Result 列表）
   - Panel 级校核: `checks[]`（选择性等）, `check_summary{}`

3. **Project Report** — 整个项目
   - 项目信息: `version`, `project_name`, `generated_at`, `roots[]`, `distribution_systems[]`
   - 系统结果: `systems[]`（按 bottom_up 顺序，Panel Result 列表）
   - 问题汇总: `issues[]`（项目级 error/warning 汇总）
   - 统计: `summary{}`, `required_blocks[]`

### 字段映射（现有代码 → 新契约）

| 现有字段 | 新契约字段 |
|---|---|
| `circuit.adopted_load_kw` | `Design Node Result.adopted_load_kw` |
| `circuit.breaker_model` (auto) | `auto_breaker.model` |
| `circuit.breaker_In` | `auto_breaker.In` |
| `circuit.cable` (auto) | `auto_cable.model` |
| `panel.total_load` | `Panel Result.total_load_kw` |
| `panel.calculated["incomer_breaker"]` | `auto_incomer_breaker.model` |
| `orchestrator.report["generated_systems"]` | `Project Report.systems` (升级版) |

### 并行开发约束

- **禁止**修改 `src/result_schema.py` 的字段定义，除非三方确认
- 阶段3/4/5 的实现代码可以自由创建，但**输出必须能映射到上述三个结构**
- `report.json` 的最终格式由 `Project Report` 定义

---

## 阶段3：选型与校核重构 🔜 待开始

---

## 阶段4：人工覆盖规则重做 🔜 待开始

---

## 阶段5：报告体系升级 🔜 待开始

---

## 阶段6：UI 重构 🔜 待开始

---

## 阶段7：DXF / Excel 输出适配 🔜 待开始

---

## MVP 范围

1. Panel / Circuit / Feeder 支持
2. design_load_kw / design_capacity_kw / capacity_mode=max
3. 全项目拓扑排序
4. 自底向上负荷汇总
5. 自动断路器/电缆选型
6. report 展示容量来源
7. CLI 跑通（暂不做 GUI）
