"""
约束层 - 应用布局约束
"""
from .model_builder import Node, find_node_by_id
from typing import Dict, Any, Tuple


def apply_constraints(model: Node, constraints: dict) -> Tuple[Node, Dict[str, Any]]:
    """应用布局约束，返回带约束注解的模型"""
    constraint_items = constraints.get("constraints", {})
    applied = {}

    for node_id, constraint in constraint_items.items():
        node = find_node_by_id(model, node_id)
        if node:
            # 暂存约束信息，布局引擎会使用
            node._constraint = constraint
            applied[node_id] = constraint

    return model, applied
