"""
测试布局引擎
"""
import pytest
from src.model_builder import Panel, Circuit, Reference, Node, NodeType, Port, PortDirection
from src.layout_engine import layout_nodes


def _make_panel_with_children(num_children=2):
    """构建带子节点的 Panel"""
    panel = Panel(id="P1", type=NodeType.PANEL, x=0, y=0, width=200, height=100)
    panel.ports = [Port(node_id="P1", direction=PortDirection.OUT, rel_x=0.5, rel_y=1.0)]

    for i in range(num_children):
        child = Circuit(id=f"C{i+1}", type=NodeType.CIRCUIT, width=80, height=40)
        child.ports = [Port(node_id=f"C{i+1}", direction=PortDirection.IN, rel_x=0.5, rel_y=0.0)]
        panel.children.append(child)

    return panel


class TestLayoutNodes:
    """测试布局引擎"""

    def test_basic_layout(self):
        """基本布局：Panel 在顶部，子节点在下方"""
        panel = _make_panel_with_children(2)
        config = {"vertical_spacing": 30, "start_x": 100, "start_y": 200}

        result = layout_nodes(panel, config)

        # Panel 应该在 (100, 200)
        assert result.x == 100
        assert result.y == 200

        # 子节点应该在 Panel 下方
        for i, child in enumerate(panel.children):
            assert child.y < panel.y  # 子节点在下方（y 更小）
            assert child.x == 100 + (200 - 80) / 2  # 水平居中

    def test_vertical_spacing(self):
        """验证垂直间距"""
        panel = _make_panel_with_children(2)
        spacing = 30
        config = {"vertical_spacing": spacing, "start_x": 100, "start_y": 200}

        layout_nodes(panel, config)

        # 检查子节点之间的间距
        c1 = panel.children[0]
        c2 = panel.children[1]

        # c1 在 c2 上方（c1.y > c2.y）
        assert c1.y < panel.y - panel.height  # c1 在 Panel 下方
        assert c2.y < c1.y - c1.height  # c2 在 c1 下方

    def test_start_position(self):
        """验证起始位置"""
        panel = _make_panel_with_children(1)
        config = {"vertical_spacing": 30, "start_x": 500, "start_y": 800}

        layout_nodes(panel, config)

        assert panel.x == 500
        assert panel.y == 800

    def test_not_panel_root(self):
        """非 Panel 根节点应直接返回"""
        node = Node(id="N1", type=NodeType.CIRCUIT)
        config = {}

        result = layout_nodes(node, config)
        assert result is node

    def test_empty_children(self):
        """没有子节点时，只布局 Panel"""
        panel = Panel(id="P1", type=NodeType.PANEL, width=200, height=100)
        config = {"vertical_spacing": 30, "start_x": 100, "start_y": 200}

        result = layout_nodes(panel, config)
        assert result.x == 100
        assert result.y == 200
        assert len(result.children) == 0

    def test_constraint_offset(self):
        """测试约束偏移"""
        panel = _make_panel_with_children(1)
        config = {"vertical_spacing": 30, "start_x": 100, "start_y": 200}

        # 添加约束
        panel.children[0]._constraint = {"type": "relative", "dx": 50, "dy": -20}

        layout_nodes(panel, config)

        child = panel.children[0]
        base_x = 100 + (200 - 80) / 2
        # x 应该有 dx 偏移
        assert child.x == base_x + 50
        # y 应该有 dy 偏移
        base_y = 200 - 100 - 30
        assert child.y == base_y - 20

    def test_multiple_children_layout(self):
        """测试多个子节点的布局"""
        panel = _make_panel_with_children(3)
        config = {"vertical_spacing": 30, "start_x": 100, "start_y": 200}

        layout_nodes(panel, config)

        # 验证所有子节点都在 Panel 下方且互不重叠
        prev_y = panel.y - panel.height
        for child in panel.children:
            assert child.y < prev_y  # 每个子节点都在前一个下方
            assert child.x == 100 + (200 - 80) / 2  # 水平居中
            prev_y = child.y - child.height

    def test_reference_node_layout(self):
        """测试 Reference 节点的布局"""
        panel = Panel(id="P1", type=NodeType.PANEL, width=200, height=100)
        panel.ports = [Port(node_id="P1", direction=PortDirection.OUT, rel_x=0.5, rel_y=1.0)]

        ref = Reference(id="REF1", type=NodeType.REFERENCE, width=100, height=60)
        ref.ports = [Port(node_id="REF1", direction=PortDirection.IN, rel_x=0.5, rel_y=0.0)]
        panel.children.append(ref)

        config = {"vertical_spacing": 30, "start_x": 100, "start_y": 200}
        layout_nodes(panel, config)

        assert ref.y < panel.y - panel.height  # Reference 在 Panel 下方
        assert ref.x == 100 + (200 - 100) / 2  # 水平居中
