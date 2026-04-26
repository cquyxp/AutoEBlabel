"""
主控入口 - 协调各层

阶段2改造：使用 ProjectGraph 全项目拓扑，停止逐个 panel 孤立计算。
"""

import os
import json
import logging
from typing import Dict, Any, List

VERSION = "2.0"  # 项目版本，写入 DXF XData

from . import data_loader
from . import model_builder
from . import parameter_overrides
from . import constraint_applier
from . import fm_mapper
from . import layout_engine
from . import routing_engine
from . import cad_renderer
from . import load_calculator
from . import excel_exporter
from . import load_aggregator
from . import constraint_propagator
from . import device_selector
from . import override_resolver
from .project_graph import ProjectGraph
from .project_validator import ProjectValidator
from .block_utils import extract_required_blocks

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def run_generation(project_path: str, output_dir: str) -> bool:
    """
    主入口函数（阶段2版本）。
    返回 True 表示成功，False 表示失败（至少一个 FATAL 错误）。
    """
    try:
        logger.info("=" * 60)
        logger.info("开始生成电气系统图（阶段2：全项目拓扑）")
        logger.info("=" * 60)

        # 1. 加载项目
        logger.info("步骤 1: 加载项目")
        project = data_loader.load_project(project_path)
        project_version = project.get('version', VERSION)
        logger.info(f"加载项目: {project.get('project_name', 'Unnamed')} (v{project_version})")

        # 2. 加载配置
        logger.info("步骤 2: 加载配置")
        config_base = os.path.join(os.path.dirname(__file__), "..", "configs")
        layout_config = data_loader.load_config(
            project.get("default_layout_config", os.path.join(config_base, "layout_default.json"))
        )
        fm_config = data_loader.load_config(
            project.get("default_fm_config", os.path.join(config_base, "fm_default.json"))
        )
        calc_config = data_loader.load_config(
            project.get("default_calc_config", os.path.join(config_base, "calc_default.json"))
        )
        routing_config = data_loader.load_config(
            project.get("default_routing_config", os.path.join(config_base, "routing_default.json"))
        )

        # 确保输出目录
        os.makedirs(output_dir, exist_ok=True)
        logger.info(f"输出目录: {output_dir}")

        # 3. 构建 ProjectGraph，一次性加载全项目
        logger.info("步骤 3: 构建全项目拓扑")
        graph = ProjectGraph(project_path)
        graph.load()

        panels = graph.panels
        logger.info(f"已加载 {len(panels)} 个配电箱: {list(panels.keys())}")
        logger.info(f"已识别 {len(graph.feeders)} 个馈线: {list(graph.feeders.keys())}")

        # 4. 校验设计输入
        logger.info("步骤 4: 校验设计输入")
        validator = ProjectValidator(graph)
        errors = validator.validate()
        if validator.has_errors():
            logger.error("设计输入校验失败:")
            for err in errors:
                if err.severity == "error":
                    logger.error(f"  [ERROR] {err}")
            # 致命错误，终止生成
            return False
        if validator.has_warnings():
            logger.warning("设计输入校验警告:")
            for err in errors:
                if err.severity == "warning":
                    logger.warning(f"  [WARN] {err}")

        # 5. 自底向上负荷汇总
        logger.info("步骤 5: 自底向上负荷汇总")
        load_aggregator.aggregate(graph, calc_config)
        for panel_id, panel in panels.items():
            logger.info(f"  Panel {panel_id}: total_load={panel.total_load}kW")

        # 6. 自顶向下约束传播
        logger.info("步骤 6: 自顶向下约束传播")
        constraint_propagator.propagate(graph, calc_config)

        # 初始化报告（支持多棵树的森林结构）
        roots = graph.get_roots()
        report = {
            "version": "2.0",
            "project_name": project.get("project_name"),
            "roots": roots,  # 支持多个根节点（多配电系统）
            "required_blocks": extract_required_blocks(fm_config),
            "generated_systems": []
        }

        logger.info(f"配电系统根节点: {roots}")

        success = True

        # 7. 对每个 panel 进行设备选型、渲染
        logger.info("步骤 7: 逐个处理配电箱（选型、渲染）")
        bottom_up_order = graph.topological_sort_bottom_up()

        for panel_id in bottom_up_order:
            panel = panels[panel_id]
            logger.info(f"处理配电箱: {panel_id}")

            try:
                system_ok = _process_panel(
                    panel=panel,
                    project_path=project_path,
                    output_dir=output_dir,
                    layout_config=layout_config,
                    fm_config=fm_config,
                    calc_config=calc_config,
                    routing_config=routing_config,
                    project_version=project_version,
                )
                success = success and system_ok
                status = "success" if system_ok else "failed"
                report["generated_systems"].append({
                    "id": panel_id,
                    "status": status,
                    "output_file": f"{panel_id}.dxf"
                })
            except Exception as e:
                logger.exception(f"处理配电箱 {panel_id} 失败")
                success = False
                report["generated_systems"].append({
                    "id": panel_id,
                    "status": "failed",
                    "error": str(e)
                })

        # 8. 写入报告
        report_path = os.path.join(output_dir, "report.json")
        with open(report_path, 'w', encoding='utf-8') as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
        logger.info(f"已生成报告: {report_path}")

        # 总结
        logger.info("=" * 60)
        if success:
            logger.info("生成完成: 全部成功")
        else:
            logger.warning("生成完成: 部分系统失败")
        logger.info("=" * 60)

        return success

    except Exception as e:
        logger.exception("生成过程发生严重错误")
        return False


def _process_panel(
    panel: model_builder.Panel,
    project_path: str,
    output_dir: str,
    layout_config: Dict[str, Any],
    fm_config: Dict[str, Any],
    calc_config: Dict[str, Any],
    routing_config: Dict[str, Any],
    project_version: str = VERSION,
) -> bool:
    """处理单个配电箱：选型、约束应用、布局、渲染"""
    panel_id = panel.id
    logger.debug(f"[{panel_id}] 步骤 a: 加载约束和覆盖")
    constraints = data_loader.load_constraints(
        os.path.join(project_path, "constraints", "overrides.json")
    )
    overrides = data_loader.load_parameter_overrides(panel_id, project_path)

    logger.debug(f"[{panel_id}] 步骤 b: 应用参数覆盖（仅设备选型，不覆盖容量）")
    parameter_overrides.apply_parameter_overrides(panel, overrides)

    logger.debug(f"[{panel_id}] 步骤 c: 设备选型（AI-1 device_selector）")
    # 阶段2：panel.total_load 已由 load_aggregator 汇总完成
    # 使用 device_selector 为子节点写入 auto_breaker / auto_cable
    for child in panel.children:
        if isinstance(child, model_builder.Circuit):
            result = device_selector.select_for_circuit(child, calc_config)
            child.auto_breaker = result.get("auto_breaker") or {}
            child.auto_cable = result.get("auto_cable") or {}
            child.calculated_current_a = result.get("calculated_current_a", 0.0)
        elif isinstance(child, model_builder.Feeder):
            result = device_selector.select_for_feeder(child, calc_config)
            child.auto_breaker = result.get("auto_breaker") or {}
            child.auto_cable = result.get("auto_cable") or {}
            child.calculated_current_a = result.get("calculated_current_a", 0.0)

    # 为 panel 进线选型，写入 auto_incomer_breaker / auto_incomer_cable
    total = panel.total_load
    voltage = 380
    power_factor = 0.9
    incomer_current = (total * 1000) / (1.732 * voltage * power_factor)
    panel.calculated["incomer_current_a"] = round(incomer_current, 2)
    panel.calculated["total_load_kw"] = round(total, 2)

    if incomer_current > 0:
        breaker = device_selector.select_breaker_with_verification(
            incomer_current, calc_config, {}
        )
        panel.auto_incomer_breaker = breaker or {}
        cable = device_selector.select_cable_with_verification(
            breaker.get("In", 0) if breaker else 0,
            incomer_current,
            20.0,  # 进线默认长度
            voltage,
            power_factor,
            {},
            calc_config
        )
        panel.auto_incomer_cable = cable or {}

    logger.debug(f"[{panel_id}] 步骤 c2: 解析覆盖与生成最终结果（AI-2 override_resolver）")
    override_resolver.resolve_all(panel)

    logger.debug(f"[{panel_id}] 步骤 c3: 工程校核（AI-3 engineering_checker）")
    from . import engineering_checker
    # 对子节点校核，结果写入 node.checks / node.check_summary
    for child in panel.children:
        if isinstance(child, (model_builder.Circuit, model_builder.Feeder)):
            engineering_checker.check_design_node(child, calc_config)
    # 对 panel 进线校核，结果写入 panel.checks / panel.check_summary
    engineering_checker.check_panel_incomer(panel, panel.children, calc_config)

    logger.debug(f"[{panel_id}] 步骤 d: 导出 Excel 负荷表")
    xlsx_path = os.path.join(output_dir, f"{panel_id}.xlsx")
    excel_exporter.export_load_schedule(panel, xlsx_path)

    logger.debug(f"[{panel_id}] 步骤 e: 应用布局约束")
    panel, _ = constraint_applier.apply_constraints(panel, constraints)

    logger.debug(f"[{panel_id}] 步骤 f: 组件映射")
    panel = fm_mapper.map_components(panel, fm_config)

    logger.debug(f"[{panel_id}] 步骤 g: 布局")
    panel = layout_engine.layout_nodes(panel, layout_config)

    logger.debug(f"[{panel_id}] 步骤 h: 路由")
    connections = routing_engine.calculate_routes(panel, routing_config)
    logger.debug(f"[{panel_id}] 生成 {len(connections)} 条连接路径")

    logger.debug(f"[{panel_id}] 步骤 i: 渲染 DXF")
    output_path = os.path.join(output_dir, f"{panel_id}.dxf")
    render_ok = cad_renderer.render_dwg(
        panel, connections, output_path,
        version=project_version, fm_config=fm_config
    )

    logger.debug(f"[{panel_id}] 步骤 j: 更新 _calculated 字段")
    system_file = None
    for sys_info in data_loader.load_project(project_path).get("systems", []):
        if sys_info.get("id") == panel_id:
            system_file = sys_info.get("file")
            break
    if system_file:
        system_data = data_loader.load_system(os.path.join(project_path, system_file))
        system_data["_calculated"] = panel.calculated
        with open(os.path.join(project_path, system_file), 'w', encoding='utf-8') as f:
            json.dump(system_data, f, indent=2, ensure_ascii=False)
        logger.info(f"已更新 {system_file} 的 _calculated 字段")

    return render_ok


# TODO: 已废弃 - 由 device_selector + override_resolver 替代
def _select_devices_for_panel(panel: model_builder.Panel, calc_config: Dict[str, Any]) -> None:
    """
    @deprecated: 已由 device_selector + override_resolver 替代。
    为 panel 及其子节点选择断路器和电缆。
    """
    logger.warning("_select_devices_for_panel() 已废弃，请使用 device_selector + override_resolver")
    from .model_builder import Circuit, Feeder, Spare
    from .library_loader import select_breaker_with_verification, select_cable_with_verification

    use_engineering_mode = calc_config.get("use_engineering_mode", True)

    for child in panel.children:
        if isinstance(child, Circuit):
            _select_circuit_devices(child, calc_config, use_engineering_mode)
        elif isinstance(child, Feeder):
            _select_feeder_devices(child, calc_config, use_engineering_mode)

    total = panel.total_load
    voltage = 380
    power_factor = 0.9
    incomer_current = (total * 1000) / (1.732 * voltage * power_factor)

    if use_engineering_mode:
        breaker = select_breaker_with_verification(incomer_current, calc_config, {})
        panel.calculated["incomer_breaker"] = breaker["model"]
    else:
        panel.calculated["incomer_breaker"] = load_calculator.auto_select_breaker(incomer_current, calc_config)

    panel.calculated["total_load_kw"] = round(total, 2)
    panel.calculated["incomer_current_a"] = round(incomer_current, 2)


# TODO: 已废弃 - 由 device_selector.select_for_circuit() 替代
def _select_circuit_devices(circuit: model_builder.Circuit, calc_config: Dict[str, Any], use_engineering_mode: bool) -> None:
    """@deprecated: 已由 device_selector.select_for_circuit() 替代"""
    logger.warning("_select_circuit_devices() 已废弃，请使用 device_selector.select_for_circuit()")
    from .library_loader import select_breaker_with_verification, select_cable_with_verification

    if not circuit.breaker_model:
        if use_engineering_mode:
            categories = calc_config.get("categories", {})
            cat_config = categories.get(circuit.category, {})
            voltage = cat_config.get("voltage", 220)
            if voltage >= 380:
                Ic = (circuit.adopted_load_kw * 1000) / (1.732 * voltage * circuit.power_factor)
            else:
                Ic = (circuit.adopted_load_kw * 1000) / (voltage * circuit.power_factor)
            breaker = select_breaker_with_verification(Ic, calc_config, cat_config)
            circuit.breaker_model = breaker["model"]
            circuit.breaker_In = breaker["In"]
            circuit.breaker_Icu = breaker["Icu"]
            circuit.breaker_Iop = breaker["Iop"]
            circuit.verification_result["breaker"] = breaker["verification"]
        else:
            voltage = 220
            categories = calc_config.get("categories", {})
            cat_config = categories.get(circuit.category, {})
            voltage = cat_config.get("voltage", 220)
            if voltage >= 380:
                Ic = (circuit.adopted_load_kw * 1000) / (1.732 * voltage * circuit.power_factor)
            else:
                Ic = (circuit.adopted_load_kw * 1000) / (voltage * circuit.power_factor)
            circuit.breaker_model = load_calculator.auto_select_breaker(Ic, calc_config)

    if not circuit.cable:
        if use_engineering_mode and circuit.breaker_In > 0:
            categories = calc_config.get("categories", {})
            cat_config = categories.get(circuit.category, {})
            voltage = cat_config.get("voltage", 220)
            cable = select_cable_with_verification(
                circuit.breaker_In,
                circuit.breaker_current if circuit.breaker_current > 0 else (circuit.adopted_load_kw * 1000) / (voltage * circuit.power_factor),
                circuit.cable_length_m,
                voltage,
                circuit.power_factor,
                cat_config,
                calc_config
            )
            circuit.cable = cable["model"]
            circuit.cable_selection_reason = cable["reason"]
            circuit.verification_result["cable"] = cable["verification"]


# TODO: 已废弃 - 由 device_selector.select_for_feeder() 替代
def _select_feeder_devices(feeder: model_builder.Feeder, calc_config: Dict[str, Any], use_engineering_mode: bool) -> None:
    """@deprecated: 已由 device_selector.select_for_feeder() 替代"""
    logger.warning("_select_feeder_devices() 已废弃，请使用 device_selector.select_for_feeder()")
    from .library_loader import select_breaker_with_verification, select_cable_with_verification

    if not feeder.breaker_model:
        if use_engineering_mode:
            Ic = (feeder.adopted_load_kw * 1000) / (1.732 * 380 * 0.9)
            breaker = select_breaker_with_verification(Ic, calc_config, {})
            feeder.breaker_model = breaker["model"]
            feeder.breaker_In = breaker["In"]
            feeder.breaker_Icu = breaker["Icu"]
            feeder.breaker_Iop = breaker["Iop"]
            feeder.verification_result["breaker"] = breaker["verification"]
        else:
            Ic = (feeder.adopted_load_kw * 1000) / (1.732 * 380 * 0.9)
            feeder.breaker_model = load_calculator.auto_select_breaker(Ic, calc_config)

    if not feeder.cable:
        if use_engineering_mode and feeder.breaker_In > 0:
            cable = select_cable_with_verification(
                feeder.breaker_In,
                (feeder.adopted_load_kw * 1000) / (1.732 * 380 * 0.9),
                feeder.cable_length_m if feeder.cable_length_m > 0 else 20.0,
                380,
                0.9,
                {},
                calc_config
            )
            feeder.cable = cable["model"]
            feeder.cable_selection_reason = cable["reason"]
            feeder.verification_result["cable"] = cable["verification"]
