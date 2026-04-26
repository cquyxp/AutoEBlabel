"""
测试路由引擎
"""
import pytest
from src.model_builder import Panel, Circuit, Node, NodeType, Port, PortDirection
from src.routing_engine import (
    calculate_routes, Connection, Obstacle,
    _orthogonal_path_hv, _orthogonal_path_vh,
    _path_has_collision, _collect_obstacles,
    _find_port, _port_abs_pos
)


def _make_simple_panel():
    """构建带一个回路的简单 Panel"""
    panel = Panel(id="P1", type=NodeType.PANEL, x=100, y=200, width=200, height=100)
    panel.ports = [Port(node_id="P1", direction=PortDirection.OUT, rel_x=0.5, rel_y=1.0)]
    circuit = Circuit(id="C1", type=NodeType.CIRCUIT, x=100, y=70, width=80, height=40)
    circuit.ports = [Port(node_id="C1", direction=PortDirection.IN, rel_x=0.5, rel_y=0.0)]
    panel.children.append(circuit)
    return panel, circuit


class TestOrthogonalPaths:
    """测试正交路径生成"""

    def test_hv_basic(self):
        start = (0, 0)
        end = (100, -100)
        path = _orthogonal_path_hv(start, end, 10)
        assert len(path) == 3
        assert path[0] == start
        assert path[1] == (100, 0)
        assert path[2] == end

    def test_vh_basic(self):
        start = (0, 0)
        end = (100, -100)
        path = _orthogonal_path_vh(start, end, 10)
        assert len(path) == 3
        assert path[0] == start
        assert path[1] == (0, -100)
        assert path[2] == end

    def test_hv_small_horizontal_distance(self):
        """水平距离太小时应添加拐点"""
        start = (0, 0)
        end = (5, -100)
        path = _orthogonal_path_hv(start, end, 10)
        assert len(path) == 4

    def test_vh_small_vertical_distance(self):
        """垂直距离太小时应添加拐点"""
        start = (0, 0)
        end = (100, -5)
        path = _orthogonal_path_vh(start, end, 10)
        assert len(path) == 4

    def test_same_point(self):
        """起终点相同时返回两点"""
        point = (50, 50)
        path = _orthogonal_path_hv(point, point, 10)
        assert len(path) == 2
        assert path[0] == path[1] == point


class TestObstacleDetection:
    """测试障碍物检测和碰撞"""

    def test_obstacle_contains_point(self):
        obs = Obstacle(0, 100, 100, 0)
        assert obs.contains_point(50, 50)
        assert not obs.contains_point(150, 50)
        assert not obs.contains_point(50, 150)

    def test_obstacle_contains_point_with_margin(self):
        obs = Obstacle(0, 100, 100, 0)
        # 在边界外 margin 内也算碰撞
        assert obs.contains_point(101, 50, margin=5)
        assert obs.contains_point(-1, 50, margin=5)

    def test_path_no_collision(self):
        obs = Obstacle(50, 50, 100, 0)
        # 路径在障碍物左侧，无碰撞
        path = [(0, 25), (30, 25)]
        assert not _path_has_collision(path, [obs])

    def test_path_with_collision(self):
        obs = Obstacle(50, 50, 100, 0)
        # 路径穿过障碍物
        path = [(0, 25), (150, 25)]
        assert _path_has_collision(path, [obs])


class TestPortOperations:
    """测试端口操作"""

    def test_find_out_port(self):
        node = Panel(id="P1", type=NodeType.PANEL)
        node.ports = [
            Port(node_id="P1", direction=PortDirection.OUT, rel_x=0.5, rel_y=1.0),
            Port(node_id="P1", direction=PortDirection.IN, rel_x=0.5, rel_y=0.0),
        ]
        port = _find_port(node, PortDirection.OUT)
        assert port is not None
        assert port.direction == PortDirection.OUT

    def test_find_nonexistent_port(self):
        node = Panel(id="P1", type=NodeType.PANEL)
        node.ports = []
        port = _find_port(node, PortDirection.OUT)
        assert port is None

    def test_port_abs_pos(self):
        node = Panel(id="P1", type=NodeType.PANEL, x=100, y=200, width=200, height=100)
        port = Port(node_id="P1", direction=PortDirection.OUT, rel_x=0.5, rel_y=1.0)
        x, y = _port_abs_pos(node, port)
        assert x == 200.0  # 100 + 0.5 * 200
        assert y == 100.0  # 200 - 1.0 * 100


class TestCollectObstacles:
    """测试障碍物收集"""

    def test_collect_from_panel(self):
        panel, circuit = _make_simple_panel()
        obstacles = _collect_obstacles(panel)
        assert len(obstacles) >= 1

    def test_collect_excludes_specified_nodes(self):
        panel, circuit = _make_simple_panel()
        obstacles = _collect_obstacles(panel, exclude_nodes=[panel])
        ids = [o.exclude_id for o in obstacles]
        assert panel.id not in ids


class TestCalculateRoutes:
    """测试路由计算主函数"""

    def test_simple_routing(self):
        panel, circuit = _make_simple_panel()
        config = {"route_style": "orthogonal", "line_spacing": 10, "enable_obstacle_avoidance": False}
        connections = calculate_routes(panel, config)
        assert len(connections) == 1
        assert connections[0].from_node.id == "P1"
        assert connections[0].to_node.id == "C1"
        assert len(connections[0].path) >= 2

    def test_no_children(self):
        panel = Panel(id="P1", type=NodeType.PANEL)
        config = {}
        connections = calculate_routes(panel, config)
        assert len(connections) == 0

    def test_not_panel_root(self):
        node = Node(id="N1", type=NodeType.CIRCUIT)
        config = {}
        connections = calculate_routes(node, config)
        assert len(connections) == 0

    def test_straight_route(self):
        panel, circuit = _make_simple_panel()
        config = {"route_style": "straight", "enable_obstacle_avoidance": False}
        connections = calculate_routes(panel, config)
        assert len(connections) == 1
        path = connections[0].path
        assert len(path) == 2  # 直线只有起终点

    def test_with_obstacle_avoidance(self):
        panel, circuit = _make_simple_panel()
        config = {"route_style": "orthogonal", "line_spacing": 10, "enable_obstacle_avoidance": True, "obstacle_margin": 5, "max_avoidance_attempts": 5}
        connections = calculate_routes(panel, config)
        assert len(connections) == 1
