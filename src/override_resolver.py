"""
覆盖解析器 - 合并 auto 选型与 manual 覆盖，生成 final 结果
符合 result_schema.py 契约
"""
from .model_builder import Node, Panel, Circuit, Feeder, find_node_by_id
import logging

logger = logging.getLogger(__name__)


def resolve_all(root: Node) -> None:
    """递归处理整棵树，为所有节点生成 final_breaker / final_cable"""
    _resolve_node(root)
    for child in root.children:
        resolve_all(child)


def _resolve_node(node: Node) -> None:
    """处理单个节点"""
    if isinstance(node, (Circuit, Feeder)):
        _resolve_device_fields(node)
    elif isinstance(node, Panel):
        _resolve_incomer_fields(node)


def _resolve_device_fields(node: Node) -> None:
    """为 Circuit/Feeder 生成 final_breaker 和 final_cable"""
    # 确保 auto_* 已填充（从现有字段组装，兜底）
    if not node.auto_breaker and node.breaker_model:
        node.auto_breaker = _build_breaker_dict(
            model=node.breaker_model,
            In=node.breaker_In,
            Icu=node.breaker_Icu,
            Iop=node.breaker_Iop,
        )
        logger.info(f"节点 {node.id} 从旧字段组装 auto_breaker: {node.auto_breaker}")

    if not node.auto_cable and node.cable:
        node.auto_cable = _build_cable_dict(model=node.cable)
        logger.info(f"节点 {node.id} 从旧字段组装 auto_cable: {node.auto_cable}")

    # 处理 auto 为 None 的情况（AI-1 跳过选型时返回 None）
    if node.auto_breaker is None:
        node.auto_breaker = {}
    if node.auto_cable is None:
        node.auto_cable = {}

    # 检查 auto_* 是否为空
    if not node.auto_breaker:
        logger.warning(f"节点 {node.id} auto_breaker 为空，final 结果可能不完整")
    if not node.auto_cable:
        logger.warning(f"节点 {node.id} auto_cable 为空，final 结果可能不完整")

    # 合并 manual_override → final
    manual = node.manual_override or {}
    source = manual.get("override_source", "manual")

    node.final_breaker = _merge_breaker(node.auto_breaker, manual, source)
    node.final_cable = _merge_cable(node.auto_cable, manual, source)


def _resolve_incomer_fields(panel: Panel) -> None:
    """为 Panel 进线生成 final_incomer_*"""
    # 从 calculated 组装 auto 进线（兜底）
    if not panel.auto_incomer_breaker and panel.calculated.get("incomer_breaker"):
        panel.auto_incomer_breaker = _build_breaker_dict(
            model=panel.calculated["incomer_breaker"]
        )
        logger.info(f"Panel {panel.id} 从 calculated 组装 auto_incomer_breaker")

    if not panel.auto_incomer_cable and panel.calculated.get("incomer_cable"):
        panel.auto_incomer_cable = _build_cable_dict(
            model=panel.calculated["incomer_cable"]
        )
        logger.info(f"Panel {panel.id} 从 calculated 组装 auto_incomer_cable")

    # 处理 auto 为 None 的情况
    if panel.auto_incomer_breaker is None:
        panel.auto_incomer_breaker = {}
    if panel.auto_incomer_cable is None:
        panel.auto_incomer_cable = {}

    # 检查 auto_* 是否为空
    if not panel.auto_incomer_breaker:
        logger.warning(f"Panel {panel.id} auto_incomer_breaker 为空，final 结果可能不完整")
    if not panel.auto_incomer_cable:
        logger.warning(f"Panel {panel.id} auto_incomer_cable 为空，final 结果可能不完整")

    # 合并 manual_incomer_override → final
    manual = panel.manual_incomer_override or {}
    source = manual.get("override_source", "manual")

    panel.final_incomer_breaker = _merge_breaker(panel.auto_incomer_breaker, manual, source)
    panel.final_incomer_cable = _merge_cable(panel.auto_incomer_cable, manual, source)


def _merge_breaker(auto: dict, manual: dict, source: str) -> dict:
    """合并 auto 与 manual 生成 final_breaker"""
    if "breaker_model" in manual:
        # 使用 manual 的，但保留 auto 中的 In/Icu/Iop（如果 manual 未提供）
        return {
            "model": manual["breaker_model"],
            "In": manual.get("breaker_In", auto.get("In", 0.0)),
            "Icu": manual.get("breaker_Icu", auto.get("Icu", 0.0)),
            "Iop": manual.get("breaker_Iop", auto.get("Iop", 0.0)),
            "source": source,
        }
    return {**auto, "source": "auto"} if auto else {}


def _merge_cable(auto: dict, manual: dict, source: str) -> dict:
    """合并 auto 与 manual 生成 final_cable"""
    if "cable" in manual:
        return {
            "model": manual["cable"],
            "section_mm2": manual.get("cable_section_mm2", auto.get("section_mm2", 0.0)),
            "source": source,
        }
    return {**auto, "source": "auto"} if auto else {}


def _build_breaker_dict(model: str, In: float = 0.0, Icu: float = 0.0, Iop: float = 0.0) -> dict:
    return {"model": model, "In": In, "Icu": Icu, "Iop": Iop}


def _build_cable_dict(model: str, section_mm2: float = 0.0) -> dict:
    return {"model": model, "section_mm2": section_mm2}
