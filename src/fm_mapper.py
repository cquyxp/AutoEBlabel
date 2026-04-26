"""
组件映射层 - Feature Mapping
"""
from .model_builder import Node, Panel, Circuit, Reference, NodeType, Port, PortDirection
from typing import Dict, Any


def _map_ports(node: Node, port_configs: Dict[str, Any]):
    """从 fm_config 的 port_layouts 段配置端口相对位置"""
    type_key = None
    if isinstance(node, Panel):
        type_key = "panel"
    elif isinstance(node, Circuit):
        type_key = "circuit"
    elif isinstance(node, Reference):
        type_key = "reference"

    if not type_key or type_key not in port_configs:
        return

    type_ports = port_configs[type_key]
    new_ports = []

    for dir_name in ("in", "out"):
        direction = PortDirection.IN if dir_name == "in" else PortDirection.OUT
        for port_def in type_ports.get(dir_name, []):
            new_ports.append(Port(
                node_id=node.id,
                direction=direction,
                rel_x=port_def.get("rel_x", 0.5),
                rel_y=port_def.get("rel_y", 0.5),
            ))

    if new_ports:
        node.ports = new_ports


def map_components(model: Node, fm_config: dict) -> Node:
    """将模型映射到 CAD 组件"""
    if isinstance(model, Panel):
        model._block_name = fm_config.get("panel_block", "PANEL_STANDARD")
        model.width = fm_config.get("panel_width", 200)
        model.height = fm_config.get("panel_height", 100)
    elif isinstance(model, Circuit):
        model._block_name = fm_config.get("circuit_block", "CIRCUIT_STANDARD")
        model.width = fm_config.get("circuit_width", 80)
        model.height = fm_config.get("circuit_height", 40)
    elif isinstance(model, Reference):
        model._block_name = fm_config.get("reference_block", "REFERENCE_STANDARD")
        model.width = fm_config.get("reference_width", 100)
        model.height = fm_config.get("reference_height", 60)
    else:
        model.width = 50
        model.height = 50

    # 配置端口相对位置（覆盖 model_builder 的默认端口）
    _map_ports(model, fm_config.get("port_layouts", {}))

    for child in model.children:
        map_components(child, fm_config)

    return model
