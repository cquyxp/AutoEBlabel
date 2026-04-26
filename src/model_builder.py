"""
模型层 - 构建领域模型对象

阶段1改造：
- 新增 Feeder / Spare 节点类型
- Circuit 增加 design_load_kw（设计输入）
- 新增 adopted_load_kw / downstream_load_kw 等计算字段
- Reference 保留但仅用于兼容旧数据
"""

from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any
from enum import Enum
import json
import os


class NodeType(Enum):
    PANEL = "panel"
    CIRCUIT = "circuit"
    FEEDER = "feeder"
    SPARE = "spare"
    REFERENCE = "reference"  # 仅用于兼容旧数据


class PortDirection(Enum):
    IN = "in"
    OUT = "out"


@dataclass
class Port:
    node_id: str
    direction: PortDirection
    rel_x: float  # 0..1, 相对于节点宽度的比例
    rel_y: float  # 0..1, 相对于节点高度的比例


@dataclass
class Node:
    id: str
    type: NodeType
    parent_id: Optional[str] = None
    children: List['Node'] = field(default_factory=list)
    # 布局后填充
    x: float = 0.0
    y: float = 0.0
    width: float = 0.0
    height: float = 0.0
    ports: List[Port] = field(default_factory=list)


@dataclass
class Panel(Node):
    incomer_rating: float = 0.0
    total_load: float = 0.0  # 由引擎计算后填充（kW）
    system_id: str = "DEFAULT"  # 所属配电系统，预留字段，默认 DEFAULT
    calculated: Dict[str, Any] = field(default_factory=dict)  # 存储 _calculated 内容
    incomer_override: Dict[str, Any] = field(default_factory=dict)
    # 阶段4：进线选型结果分层（result_schema.py 契约）
    auto_incomer_breaker: Dict[str, Any] = field(default_factory=dict)
    auto_incomer_cable: Dict[str, Any] = field(default_factory=dict)
    manual_incomer_override: Dict[str, Any] = field(default_factory=dict)
    final_incomer_breaker: Dict[str, Any] = field(default_factory=dict)
    final_incomer_cable: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Circuit(Node):
    """末端回路，例如照明、插座、动力"""
    design_load_kw: float = 0.0  # 设计师填写的原始设计容量（kW）
    load: float = 0.0  # 兼容旧数据：load 映射到 design_load_kw
    category: str = ""  # lighting/socket/power
    phase: str = "L1"  # L1/L2/L3
    demand_factor: float = 0.0  # 需用系数，0.0 表示未设置，由 load_aggregator 从配置填充
    power_factor: float = 0.0  # 功率因数，0.0 表示未设置
    cable_length_m: float = 20.0  # 电缆长度(米)
    # 计算字段
    adopted_load_kw: float = 0.0  # 最终采用容量（design_load_kw * demand_factor）
    breaker_current: float = 0.0  # 计算电流（A）
    breaker_model: str = ""  # 自动选型后填充
    breaker_In: float = 0.0  # 断路器额定电流
    breaker_Icu: float = 0.0  # 极限短路分断能力
    breaker_Iop: float = 0.0  # 瞬时脱扣整定值
    cable: str = ""  # 电缆规格
    cable_selection_reason: str = ""  # 选型说明
    verification_result: Dict[str, Any] = field(default_factory=dict)  # 校验结果
    description: str = ""
    # 阶段4：选型结果分层（result_schema.py 契约）
    auto_breaker: Dict[str, Any] = field(default_factory=dict)  # 自动选型断路器
    auto_cable: Dict[str, Any] = field(default_factory=dict)  # 自动选型电缆
    manual_override: Dict[str, Any] = field(default_factory=dict)  # 人工覆盖
    final_breaker: Dict[str, Any] = field(default_factory=dict)  # 最终断路器
    final_cable: Dict[str, Any] = field(default_factory=dict)  # 最终电缆


@dataclass
class Feeder(Node):
    """馈线回路，供下级配电箱"""
    target_panel: str = ""  # 指向哪个配电箱（panel id）
    target_system: str = "DEFAULT"  # 所属配电系统，预留字段，默认 DEFAULT
    design_capacity_kw: float = 0.0  # 设计师填写的声明容量（kW）
    capacity_mode: str = "max"  # calculated / declared / max / reserve
    reserve_factor: float = 1.0  # 预留系数（仅 capacity_mode=reserve 时生效）
    cable_length_m: float = 20.0  # 电缆长度(米)，默认20m
    # 计算字段
    downstream_load_kw: float = 0.0  # 下级配电箱汇总负荷
    declared_capacity_kw: float = 0.0  # 声明容量（design_capacity_kw 的别名）
    adopted_load_kw: float = 0.0  # 最终采用容量（根据 capacity_mode 计算）
    breaker_current: float = 0.0  # 计算电流（A）
    breaker_model: str = ""  # 自动选型后填充
    breaker_In: float = 0.0
    breaker_Icu: float = 0.0
    breaker_Iop: float = 0.0
    cable: str = ""
    cable_selection_reason: str = ""
    verification_result: Dict[str, Any] = field(default_factory=dict)
    description: str = ""
    # 阶段4：选型结果分层（result_schema.py 契约）
    auto_breaker: Dict[str, Any] = field(default_factory=dict)
    auto_cable: Dict[str, Any] = field(default_factory=dict)
    manual_override: Dict[str, Any] = field(default_factory=dict)
    final_breaker: Dict[str, Any] = field(default_factory=dict)
    final_cable: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Spare(Node):
    """备用/预留回路"""
    design_capacity_kw: float = 0.0
    phase: str = "L1"
    description: str = ""


@dataclass
class Reference(Node):
    """仅用于兼容旧数据，新阶段请用 Feeder"""
    ref_system_id: str = ""
    ref_file: str = ""
    referenced_panel: Optional[Panel] = None  # 加载后指向被引用的配电箱对象
    aggregated_load: float = 0.0  # 从引用箱读取的总负荷（kW）


def find_node_by_id(root: Node, node_id: str) -> Optional[Node]:
    """递归查找节点"""
    if root.id == node_id:
        return root
    for child in root.children:
        found = find_node_by_id(child, node_id)
        if found:
            return found
    return None


def _assign_default_ports(node: Node):
    """为节点分配默认端口"""
    if isinstance(node, Panel):
        node.ports = [
            Port(node_id=node.id, direction=PortDirection.OUT, rel_x=0.5, rel_y=1.0),
            Port(node_id=node.id, direction=PortDirection.IN, rel_x=0.5, rel_y=0.0),
        ]
    elif isinstance(node, (Circuit, Feeder, Spare)):
        node.ports = [
            Port(node_id=node.id, direction=PortDirection.IN, rel_x=0.5, rel_y=0.0),
            Port(node_id=node.id, direction=PortDirection.OUT, rel_x=0.5, rel_y=1.0),
        ]
    elif isinstance(node, Reference):
        node.ports = [
            Port(node_id=node.id, direction=PortDirection.IN, rel_x=0.5, rel_y=0.0),
            Port(node_id=node.id, direction=PortDirection.OUT, rel_x=0.5, rel_y=1.0),
        ]


class ModelBuilder:
    @staticmethod
    def from_json(data: dict, project_root: str, parent_id: Optional[str] = None,
                  panel_cache: Optional[dict] = None) -> Node:
        """
        递归构建节点树。
        阶段1新增：支持 feeder / spare 类型，design_load_kw / design_capacity_kw 等字段。
        """
        node_id = data.get("id", "")
        node_type = NodeType(data.get("type", "circuit"))

        if node_type == NodeType.PANEL:
            node = Panel(
                id=node_id,
                type=node_type,
                parent_id=parent_id,
                incomer_rating=data.get("incomer", {}).get("rating", 0.0),
                calculated=data.get("_calculated", {})
            )
            if panel_cache is not None:
                panel_cache[node_id] = node

        elif node_type == NodeType.CIRCUIT:
            # 优先读取 design_load_kw，兼容旧数据 load
            design_load = data.get("design_load_kw", data.get("load", 0.0))
            node = Circuit(
                id=node_id,
                type=node_type,
                parent_id=parent_id,
                design_load_kw=design_load,
                load=design_load,  # 兼容
                category=data.get("category", ""),
                phase=data.get("phase", "L1"),
                cable_length_m=data.get("cable_length_m", 20.0),
                description=data.get("description", "")
            )

        elif node_type == NodeType.FEEDER:
            node = Feeder(
                id=node_id,
                type=node_type,
                parent_id=parent_id,
                target_panel=data.get("target_panel", ""),
                design_capacity_kw=data.get("design_capacity_kw", 0.0),
                capacity_mode=data.get("capacity_mode", "max"),
                reserve_factor=data.get("reserve_factor", 1.0),
                cable_length_m=data.get("cable_length_m", 20.0),
                description=data.get("description", "")
            )

        elif node_type == NodeType.SPARE:
            node = Spare(
                id=node_id,
                type=node_type,
                parent_id=parent_id,
                design_capacity_kw=data.get("design_capacity_kw", 0.0),
                phase=data.get("phase", "L1"),
                description=data.get("description", "")
            )

        elif node_type == NodeType.REFERENCE:
            # 阶段2：不再自动读取 ref_file，由 ProjectGraph 统一管理
            ref_file = data.get("ref_file", "")
            ref_system_id = data.get("ref_system", "")
            node = Reference(
                id=node_id,
                type=node_type,
                parent_id=parent_id,
                ref_system_id=ref_system_id,
                ref_file=ref_file
            )
        else:
            node = Node(id=node_id, type=node_type, parent_id=parent_id)

        # 分配默认端口
        _assign_default_ports(node)

        # 递归构建子节点
        for child_data in data.get("children", []):
            child = ModelBuilder.from_json(child_data, project_root, parent_id=node_id, panel_cache=panel_cache)
            node.children.append(child)

        return node
