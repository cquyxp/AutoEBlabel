"""
布局引擎 - 计算节点位置
"""
from .model_builder import Node, Panel, Circuit, Reference
from typing import Dict, Any


def layout_nodes(root: Node, layout_config: dict) -> Node:
    """
    简单的 TB（Top-Bottom）布局：
    - Panel 在顶部
    - 子节点在下方垂直排列
    """
    if not isinstance(root, Panel):
        return root

    spacing = layout_config.get("vertical_spacing", 30)
    start_x = layout_config.get("start_x", 100)
    start_y = layout_config.get("start_y", 200)

    # Panel 位置
    root.x = start_x
    root.y = start_y

    # 布局子节点
    current_y = start_y - root.height - spacing
    for child in root.children:
        child.x = start_x + (root.width - child.width) / 2
        child.y = current_y

        # 应用约束偏移
        if hasattr(child, "_constraint"):
            constraint = child._constraint
            if constraint.get("type") == "relative":
                child.x += constraint.get("dx", 0)
                child.y += constraint.get("dy", 0)

        current_y -= child.height + spacing

    return root
