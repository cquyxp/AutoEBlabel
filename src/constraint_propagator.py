"""
约束传播 - 自顶向下。

从总配向下传递约束：
- 短路电流 (Ik)
- 上级保护器整定值 (upstream_breaker_In)
- 电压降预算 (voltage_drop_budget)
- 选择性配合要求

支持多棵树的森林结构（多个独立配电系统）。
"""

from typing import Dict, Any, List
import logging

from .model_builder import Node, Panel, Circuit, Feeder, Spare
from .load_calculator import calculate_short_circuit_current
from .project_graph import ProjectGraph

logger = logging.getLogger(__name__)


def propagate(project_graph: ProjectGraph, calc_config: Dict[str, Any]) -> None:
    """
    对全项目执行自顶向下约束传播。

    支持多棵树的森林结构：
    - 获取所有 root（入度为0的panel）
    - 从每个 root 开始向下传播约束
    """
    # 计算系统短路电流
    Ik = calculate_short_circuit_current(calc_config)  # kA
    Ik_ka = Ik
    Ik_a = Ik * 1000  # A

    logger.info(f"系统短路电流: {Ik_ka}kA ({Ik_a}A)")

    # 获取所有根节点（入度为0的panel）
    roots = project_graph.get_roots()
    logger.info(f"找到 {len(roots)} 个根节点（配电系统）: {roots}")

    # 按 top_down 顺序处理所有 panel
    # 约束会在 _propagate_from_panel 中根据是否有上游自动处理
    top_down_order = project_graph.topological_sort_top_down()

    for panel_id in top_down_order:
        panel = project_graph.get_panel(panel_id)
        if panel is None:
            continue
        _propagate_from_panel(panel, project_graph, Ik_ka, calc_config)


def _propagate_from_panel(panel: Panel, project_graph: ProjectGraph,
                          Ik_ka: float, calc_config: Dict[str, Any]) -> None:
    """从 panel 向下传播约束到其子节点"""

    # panel 的进线约束
    upstream_panels = project_graph.get_upstream_panels(panel.id)

    if not upstream_panels:
        # 根节点（无上游），使用系统短路电流
        panel._constraint = {
            "Ik_ka": Ik_ka,
            "upstream_breaker_In": None,  # 无上级保护器
            "voltage_drop_budget": 5.0,  # 总压降预算 (%)
            "selectivity_level": 0,  # 第0级（电源侧）
            "system_id": panel.system_id,  # 预留：所属配电系统
        }
    else:
        # 从上游获取约束（已在处理上游时设置）
        # 如果有多个上游，使用第一个（通常是单电源）
        pass

    logger.debug(
        f"Panel {panel.id} (system={panel.system_id}): "
        f"Ik={panel._constraint.get('Ik_ka')}kA, "
        f"upstream_In={panel._constraint.get('upstream_breaker_In')}, "
        f"V_drop_budget={panel._constraint.get('voltage_drop_budget')}%"
    )

    # 向下游子节点传播约束
    for child in panel.children:
        if isinstance(child, Feeder):
            _propagate_to_feeder(child, panel, project_graph, calc_config)
        elif isinstance(child, Circuit):
            _propagate_to_circuit(child, panel)
        elif isinstance(child, Spare):
            _propagate_to_spare(child, panel)


def _propagate_to_feeder(feeder: Feeder, parent_panel: Panel,
                         project_graph: ProjectGraph, calc_config: Dict[str, Any]) -> None:
    """向 feeder 传播约束，再由 feeder 传播到 target_panel"""

    # feeder 继承上级约束
    parent_constraint = getattr(parent_panel, '_constraint', {})
    feeder._constraint = {
        "Ik_ka": parent_constraint.get("Ik_ka", 0.0),
        "upstream_breaker_In": parent_panel.calculated.get(
            "incomer_breaker_In",
            parent_constraint.get("upstream_breaker_In")
        ),
        "voltage_drop_budget": parent_constraint.get("voltage_drop_budget", 5.0) * 0.5,  # 下级分配一半
        "selectivity_level": parent_constraint.get("selectivity_level", 0) + 1,
        "system_id": parent_constraint.get("system_id", "DEFAULT"),
    }

    logger.debug(
        f"Feeder {feeder.id} -> {feeder.target_panel}: "
        f"Ik={feeder._constraint['Ik_ka']}kA, "
        f"upstream_In={feeder._constraint['upstream_breaker_In']}, "
        f"level={feeder._constraint['selectivity_level']}"
    )

    # 传播到 target_panel
    if feeder.target_panel:
        target_panel = project_graph.get_panel(feeder.target_panel)
        if target_panel:
            # target_panel 继承 feeder 的约束
            target_panel._constraint = feeder._constraint.copy()
            # 更新进线断路器（由 feeder 的选型结果决定）
            if feeder.breaker_In > 0:
                target_panel._constraint["upstream_breaker_In"] = feeder.breaker_In


def _propagate_to_circuit(circuit: Circuit, parent_panel: Panel) -> None:
    """向末端回路传播约束"""
    parent_constraint = getattr(parent_panel, '_constraint', {})
    circuit._constraint = {
        "Ik_ka": parent_constraint.get("Ik_ka", 0.0),
        "upstream_breaker_In": parent_panel.calculated.get(
            "incomer_breaker_In",
            parent_constraint.get("upstream_breaker_In")
        ),
        "voltage_drop_budget": parent_constraint.get("voltage_drop_budget", 5.0) * 0.3,  # 回路分配
        "selectivity_level": parent_constraint.get("selectivity_level", 0) + 1,
        "system_id": parent_constraint.get("system_id", "DEFAULT"),
    }


def _propagate_to_spare(spare: Spare, parent_panel: Panel) -> None:
    """向备用回路传播约束（与 circuit 类似）"""
    parent_constraint = getattr(parent_panel, '_constraint', {})
    spare._constraint = {
        "Ik_ka": parent_constraint.get("Ik_ka", 0.0),
        "upstream_breaker_In": parent_panel.calculated.get(
            "incomer_breaker_In",
            parent_constraint.get("upstream_breaker_In")
        ),
        "voltage_drop_budget": parent_constraint.get("voltage_drop_budget", 5.0) * 0.3,
        "selectivity_level": parent_constraint.get("selectivity_level", 0) + 1,
        "system_id": parent_constraint.get("system_id", "DEFAULT"),
    }
