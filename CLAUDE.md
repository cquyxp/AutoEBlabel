# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

# AutoEBlabel - 电气系统图生成引擎

数据驱动，输入 JSON，输出 DXF。支持 CLI 和 GUI (PySide6) 两种模式。

## 架构

数据流（orchestrator.py 协调）：
```
JSON (project.json + systems/*.json)
  → data_loader        # 加载文件
  → model_builder      # 构建领域模型（Panel / Circuit / Reference）
  → parameter_overrides # 手动覆盖断路器、电缆选型
  → load_calculator    # 负荷计算与选型
  → constraint_applier # 应用布局约束
  → fm_mapper          # 节点 → CAD 块映射
  → layout_engine      # 计算坐标
  → routing_engine     # 计算连线
  → cad_renderer       # 输出 DXF
  → excel_exporter    # 输出负荷表 XLSX
```

关键模型（src/model_builder.py）：
- `Panel` - 配电箱，含 `calculated` 字典存储 _calculated 计算结果
- `Circuit` - 回路，含负荷、断路器、电缆字段
- `Reference` - 引用节点，指向其他系统的配电箱，聚合其 total_load_kw

## 入口点

```bash
python run.py              # CLI 模式，运行示例项目
python main.py             # GUI 模式（需要 PySide6）
python list_required_blocks.py --output blocks.json  # 列出所需 CAD 块定义
```

## 项目结构

```
src/
  orchestrator.py        # 主控：协调上述数据流
  data_loader.py         # 数据层
  model_builder.py       # 模型层（Panel/Circuit/Reference）
  parameter_overrides.py # 参数覆盖
  load_calculator.py     # 负荷计算
  constraint_applier.py  # 约束应用
  fm_mapper.py           # 组件映射
  layout_engine.py       # 布局引擎
  routing_engine.py      # 路由引擎
  cad_renderer.py        # DXF 渲染
  excel_exporter.py      # Excel 负荷表导出
  block_utils.py         # 块定义提取工具
  library_loader.py      # 库加载器

ui/                       # PySide6 GUI
  main_window.py
  panel_editor.py
  library_manager.py

configs/                  # JSON 配置
  layout_default.json
  fm_default.json         # 节点类型 → CAD 块映射
  calc_default.json       # 负荷计算参数
  routing_default.json

examples/sample_project/  # 示例
  project.json            # 项目元信息
  systems/                # 各配电箱 JSON
  constraints/overrides.json
  parameter_overrides/    # overrides_{panel_id}.json
  output/                 # 生成结果（.dxf, .xlsx, report.json）

tests/                    # 103 个测试
```

## 命名约定
- 文件名：小写 + 下划线
- 类名：大驼峰（PascalCase）
- 函数/变量：小写 + 下划线
- 常量：全大写 + 下划线

## 关键约束
- CAD 图元必须附加 XData：APPNAME="ELEC_SYS"，包含 node_id 和 version。
- 删除旧图元时仅删除带此 XData 的图元，保留用户标注、图框。
- 负荷计算时，若 parameter_overrides 中存在 breaker_model/cable，直接使用，不重新选型。
- 引用节点聚合时，直接使用被引用配电箱的 `_calculated.total_load_kw`，不得二次乘以需用系数。
- 系统按引用关系拓扑排序处理（orchestrator._topological_sort_systems），被引用者先处理。

## 验证
```bash
python -m pytest tests/ -v          # 全部测试
python -m pytest tests/test_cad_renderer.py -v  # 单个测试文件
```

## 依赖
- ezdxf>=0.18（DXF 读写）
- openpyxl>=3.0（Excel 导出）
- PySide6（GUI，未在 requirements.txt 中，需手动安装）
- pytest>=7.0（测试）
