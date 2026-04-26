"""
负荷汇总 - 自底向上。

实现修改方案01.md中的负荷计算流程：
- 末端 circuit: design_load_kw * demand_factor -> adopted_load_kw
- 中间 feeder:
    downstream_load_kw = target_panel.total_load_kw
    declared_capacity_kw = design_capacity_kw
    adopted_load_kw 根据 capacity_mode 计算
- panel: sum(children.adopted_load_kw) -> panel.total_load_kw
"""

from typing import Dict, Any
import logging

from .model_builder import (
    Node, Panel, Circuit, Feeder, Spare, Reference, NodeType
)

logger = logging.getLogger(__name__)


def aggregate(project_graph: 'ProjectGraph', calc_config: Dict[str, Any]) -> None:
    """
    对全项目执行自底向上负荷汇总。

    流程：
    1. 按 bottom_up 顺序处理每个 panel
    2. 先递归处理子节点（circuit/feeder/spare）
    3. 再汇总到 panel.total_load_kw
    """
    bottom_up_order = project_graph.topological_sort_bottom_up()

    for panel_id in bottom_up_order:
        panel = project_graph.get_panel(panel_id)
        if panel is None:
            continue
        _process_node(panel, project_graph, calc_config)


def _process_node(node: Node, project_graph: 'ProjectGraph', calc_config: Dict[str, Any]) -> None:
    """递归处理节点及其子节点"""
    # 先递归处理子节点
    for child in node.children:
        _process_node(child, project_graph, calc_config)

    # 处理当前节点
    if isinstance(node, Circuit):
        _aggregate_circuit(node, calc_config)
    elif isinstance(node, Feeder):
        _aggregate_feeder(node, project_graph, calc_config)
    elif isinstance(node, Spare):
        _aggregate_spare(node)
    elif isinstance(node, Panel):
        _aggregate_panel(node)


def _aggregate_circuit(circuit: Circuit, calc_config: Dict[str, Any]) -> None:
    """处理末端回路"""
    # 填充 demand_factor 和 power_factor（如果未设置）
    categories = calc_config.get("categories", {})
    cat_config = categories.get(circuit.category, {})

    if circuit.demand_factor == 0.0:
        circuit.demand_factor = cat_config.get("demand_factor_default", 0.8)
    if circuit.power_factor == 0.0:
        circuit.power_factor = cat_config.get("power_factor_default", 0.9)

    # adopted_load_kw = design_load_kw * demand_factor
    circuit.adopted_load_kw = circuit.design_load_kw * circuit.demand_factor

    logger.debug(
        f"Circuit {circuit.id}: design={circuit.design_load_kw}kW, "
        f"Kd={circuit.demand_factor}, adopted={circuit.adopted_load_kw}kW"
    )


def _aggregate_feeder(feeder: Feeder, project_graph: 'ProjectGraph', calc_config: Dict[str, Any]) -> None:
    """处理馈线回路"""
    # declared_capacity_kw = design_capacity_kw
    feeder.declared_capacity_kw = feeder.design_capacity_kw

    # downstream_load_kw = target_panel.total_load_kw
    if feeder.target_panel:
        target_panel = project_graph.get_panel(feeder.target_panel)
        if target_panel:
            feeder.downstream_load_kw = target_panel.total_load
        else:
            feeder.downstream_load_kw = 0.0
            logger.warning(
                f"Feeder {feeder.id}: target_panel '{feeder.target_panel}' 未找到"
            )
    else:
        feeder.downstream_load_kw = 0.0

    # 根据 capacity_mode 计算 adopted_load_kw
    feeder.adopted_load_kw = _compute_adopted_load(feeder)

    logger.debug(
        f"Feeder {feeder.id}: mode={feeder.capacity_mode}, "
        f"downstream={feeder.downstream_load_kw}kW, "
        f"declared={feeder.declared_capacity_kw}kW, "
        f"adopted={feeder.adopted_load_kw}kW"
    )


def _compute_adopted_load(feeder: Feeder) -> float:
    """
    根据 capacity_mode 计算 feeder 的最终采用容量。

    - calculated: 采用下级箱汇总负荷
    - declared: 采用设计师填写容量
    - max: 取 max(下级汇总负荷, 设计师填写容量)
    - reserve: 采用 下级汇总负荷 * reserve_factor
    """
    mode = feeder.capacity_mode
    downstream = feeder.downstream_load_kw
    declared = feeder.declared_capacity_kw

    if mode == "calculated":
        return downstream
    elif mode == "declared":
        return declared
    elif mode == "max":
        return max(downstream, declared)
    elif mode == "reserve":
        return downstream * feeder.reserve_factor
    else:
        logger.warning(
            f"Feeder {feeder.id}: 未知 capacity_mode '{mode}'，使用 'max'"
        )
        return max(downstream, declared)


def _aggregate_spare(spare: Spare) -> None:
    """处理备用回路 - 备用容量直接作为 adopted_load_kw"""
    spare.adopted_load_kw = spare.design_capacity_kw
    logger.debug(
        f"Spare {spare.id}: capacity={spare.design_capacity_kw}kW"
    )


def _aggregate_panel(panel: Panel) -> None:
    """汇总 panel 的所有子节点的 adopted_load_kw"""
    total = 0.0
    for child in panel.children:
        if hasattr(child, 'adopted_load_kw'):
            total += child.adopted_load_kw
        elif isinstance(child, Reference):
            # 兼容旧 Reference：使用 aggregated_load
            total += child.aggregated_load

    panel.total_load = total

    # 更新 calculated 字典
    panel.calculated["total_load_kw"] = round(total, 2)

    logger.debug(
        f"Panel {panel.id}: total_load={panel.total_load}kW "
        f"(from {len(panel.children)} children)"
    )
