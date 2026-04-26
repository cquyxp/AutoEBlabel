"""
参数覆盖层 - 应用手动覆盖到 manual_override，禁止容量字段
"""
from .model_builder import Node, Panel, Circuit, Feeder, find_node_by_id, NodeType
import logging

logger = logging.getLogger(__name__)

# 禁止进入 overrides 的容量类字段
_CAPACITY_FIELDS = {
    "design_load_kw", "adopted_load_kw", "downstream_load_kw",
    "declared_capacity_kw", "design_capacity_kw",
    "load", "total_load", "incomer_rating",
    "breaker_current", "calculated_current_a",
    "demand_factor", "power_factor",
}

# 允许覆盖的设备字段
_DEVICE_FIELDS = {"breaker_model", "cable"}


def apply_parameter_overrides(model: Node, overrides: dict) -> None:
    """
    读取参数覆盖，写入节点的 manual_override 字典。
    禁止容量类字段进入 overrides，保留来源标记 manual。
    必须在负荷计算之前调用。
    """
    override_items = overrides.get("overrides", {})
    source = overrides.get("source", "manual")

    for node_id, params in override_items.items():
        # 进线覆盖
        if node_id == "incomer" and isinstance(model, Panel):
            _apply_incomer_override(model, params, source)
            continue

        node = find_node_by_id(model, node_id)
        if node is None:
            logger.warning(f"覆盖节点 {node_id} 不存在，已忽略")
            continue

        if isinstance(node, (Circuit, Feeder)):
            _apply_node_override(node, params, source)


def _apply_node_override(node: Node, params: dict, source: str) -> None:
    """将覆盖写入节点的 manual_override，过滤容量字段"""
    filtered = {}
    for key, value in params.items():
        if key in _CAPACITY_FIELDS:
            logger.warning(f"节点 {node.id} 禁止覆盖容量字段 {key}，已忽略")
            continue
        if key in _DEVICE_FIELDS:
            filtered[key] = value

    if filtered:
        node.manual_override = {
            **filtered,
            "override_source": source,
        }
        logger.info(f"节点 {node.id} 手动覆盖: {filtered}，来源: {source}")


def _apply_incomer_override(panel: Panel, params: dict, source: str) -> None:
    """将进线覆盖写入 panel.manual_incomer_override"""
    filtered = {}
    for key, value in params.items():
        if key in _CAPACITY_FIELDS:
            logger.warning(f"进线覆盖禁止覆盖容量字段 {key}，已忽略")
            continue
        if key in _DEVICE_FIELDS:
            filtered[key] = value

    if filtered:
        panel.manual_incomer_override = {
            **filtered,
            "override_source": source,
        }
        logger.info(f"Panel {panel.id} 进线手动覆盖: {filtered}，来源: {source}")
        # 同步到旧字段保持兼容
        panel.incomer_override = filtered
