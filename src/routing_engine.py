"""
路由引擎 - 计算连线路径（支持正交路由和避障）
"""
import logging
from .model_builder import Node, Panel, Port, PortDirection
from typing import List, Tuple, Dict, Any, Optional

logger = logging.getLogger(__name__)


class Connection:
    def __init__(self, from_node: Node, to_node: Node, path: List[Tuple[float, float]],
                 from_port: Port = None, to_port: Port = None):
        self.from_node = from_node
        self.to_node = to_node
        self.path = path
        self.from_port = from_port
        self.to_port = to_port


class Obstacle:
    """障碍物表示"""
    def __init__(self, x1: float, y1: float, x2: float, y2: float, exclude_node: Node = None):
        self.x1 = min(x1, x2)
        self.y1 = max(y1, y2)  # y 向上为正
        self.x2 = max(x1, x2)
        self.y2 = min(y1, y2)
        self.exclude_node = exclude_node
        self.exclude_id = exclude_node.id if exclude_node else None

    def contains_point(self, x: float, y: float, margin: float = 0) -> bool:
        """判断点是否在障碍物内（含 margin）"""
        return (self.x1 - margin <= x <= self.x2 + margin and
                self.y2 - margin <= y <= self.y1 + margin)

    def intersects_segment(self, x1: float, y1: float, x2: float, y2: float, margin: float = 0) -> bool:
        """判断线段是否与障碍物相交"""
        # 快速排除
        seg_x1 = min(x1, x2)
        seg_x2 = max(x1, x2)
        seg_y1 = min(y1, y2)
        seg_y2 = max(y1, y2)

        obs_x1 = self.x1 - margin
        obs_x2 = self.x2 + margin
        obs_y1 = self.y2 - margin
        obs_y2 = self.y1 + margin

        if seg_x2 < obs_x1 or seg_x1 > obs_x2:
            return False
        if seg_y2 < obs_y1 or seg_y1 > obs_y2:
            return False

        # 检查线段端点是否在矩形内
        if self.contains_point(x1, y1, margin) or self.contains_point(x2, y2, margin):
            return True

        # 检查线段是否与矩形的四条边相交
        def _intersect_hseg(sx1, sy1, sx2, sy2, hx1, hx2, hy):
            """检查线段是否与水平线段 (hx1,hy)-(hx2,hy) 相交"""
            if sy1 == sy2:
                if sy1 != hy:
                    return False
                return not (max(sx1, sx2) < hx1 or min(sx1, sx2) > hx2)
            t = (hy - sy1) / (sy2 - sy1)
            if not (0 <= t <= 1):
                return False
            x = sx1 + t * (sx2 - sx1)
            return hx1 <= x <= hx2

        def _intersect_vseg(sx1, sy1, sx2, sy2, vx, vy1, vy2):
            """检查线段是否与垂直线段 (vx,vy1)-(vx,vy2) 相交"""
            if sx1 == sx2:
                if sx1 != vx:
                    return False
                return not (max(sy1, sy2) < vy1 or min(sy1, sy2) > vy2)
            t = (vx - sx1) / (sx2 - sx1)
            if not (0 <= t <= 1):
                return False
            y = sy1 + t * (sy2 - sy1)
            return vy1 <= y <= vy2

        # 检查与四条边
        if _intersect_hseg(x1, y1, x2, y2, self.x1, self.x2, self.y1):
            return True
        if _intersect_hseg(x1, y1, x2, y2, self.x1, self.x2, self.y2):
            return True
        if _intersect_vseg(x1, y1, x2, y2, self.x1, self.y2, self.y1):
            return True
        if _intersect_vseg(x1, y1, x2, y2, self.x2, self.y2, self.y1):
            return True

        return False


def _port_abs_pos(node: Node, port: Port) -> Tuple[float, float]:
    """将端口的相对坐标转换为绝对坐标"""
    abs_x = node.x + port.rel_x * node.width
    abs_y = node.y - port.rel_y * node.height
    return (abs_x, abs_y)


def _find_port(node: Node, direction: PortDirection) -> Port:
    """查找节点的指定方向端口，找不到则返回 None"""
    for port in node.ports:
        if port.direction == direction:
            return port
    return None


def _collect_obstacles(root: Node, exclude_nodes: List[Node] = None) -> List[Obstacle]:
    """收集所有节点作为障碍物"""
    obstacles = []
    exclude_ids = set(n.id for n in exclude_nodes) if exclude_nodes else set()

    def collect(node: Node):
        if node.id not in exclude_ids:
            obstacles.append(Obstacle(
                node.x, node.y,
                node.x + node.width, node.y - node.height,
                exclude_node=node
            ))
        if isinstance(node, Panel):
            for child in node.children:
                collect(child)

    collect(root)
    return obstacles


def _path_has_collision(path: List[Tuple[float, float]], obstacles: List[Obstacle], margin: float = 5) -> bool:
    """检查路径是否与任何障碍物碰撞"""
    for i in range(len(path) - 1):
        x1, y1 = path[i]
        x2, y2 = path[i + 1]
        for obs in obstacles:
            if obs.intersects_segment(x1, y1, x2, y2, margin):
                return True
    return False


def _orthogonal_path_hv(
    start: Tuple[float, float],
    end: Tuple[float, float],
    spacing: float
) -> List[Tuple[float, float]]:
    """
    先水平后垂直的正交路径。
    中间拐点 x 取 start.x，y 取 end.y。
    当两点水平距离过小时，使用 spacing 偏移避免零长度线段。
    """
    sx, sy = start
    ex, ey = end

    # 如果起终点几乎重合
    if abs(sx - ex) < 0.01 and abs(sy - ey) < 0.01:
        return [start, end]

    # 水平距离太小，需要偏移
    if abs(sx - ex) < spacing:
        # 先垂直到 spacing 距离处，再水平，再垂直
        mid_y = sy - spacing if sy > ey else sy + spacing
        return [
            (sx, sy),
            (sx, mid_y),
            (ex, mid_y),
            (ex, ey),
        ]

    # 标准先水平后垂直
    return [
        (sx, sy),
        (ex, sy),
        (ex, ey),
    ]


def _orthogonal_path_vh(
    start: Tuple[float, float],
    end: Tuple[float, float],
    spacing: float
) -> List[Tuple[float, float]]:
    """
    先垂直后水平的正交路径。
    中间拐点 x 取 end.x，y 取 start.y。
    """
    sx, sy = start
    ex, ey = end

    if abs(sx - ex) < 0.01 and abs(sy - ey) < 0.01:
        return [start, end]

    if abs(sy - ey) < spacing:
        mid_x = sx + spacing if sx < ex else sx - spacing
        return [
            (sx, sy),
            (mid_x, sy),
            (mid_x, ey),
            (ex, ey),
        ]

    # 标准先垂直后水平
    return [
        (sx, sy),
        (sx, ey),
        (ex, ey),
    ]


def _route_style_for_nodes(from_node: Node, to_node: Node) -> str:
    """
    根据 from/to 节点的几何关系决定路由风格。
    如果 to 在 from 下方（sy > ey），使用先垂直后水平（VH）更自然，
    否则使用先水平后垂直（HV）。
    默认 VH（自上而下布局最常见）。
    """
    return "vh"


def _try_alternative_route(
    start: Tuple[float, float],
    end: Tuple[float, float],
    obstacles: List[Obstacle],
    spacing: float,
    margin: float,
    attempt: int = 0
) -> Optional[List[Tuple[float, float]]]:
    """尝试绕道路由，最多尝试几种变体"""
    sx, sy = start
    ex, ey = end

    # 尝试不同的绕道策略
    strategies = []

    # 策略 1: 向左绕道
    min_x = min(sx, ex) - spacing * (attempt + 1)
    strategies.append([
        (sx, sy),
        (min_x, sy),
        (min_x, ey),
        (ex, ey),
    ])

    # 策略 2: 向右绕道
    max_x = max(sx, ex) + spacing * (attempt + 1)
    strategies.append([
        (sx, sy),
        (max_x, sy),
        (max_x, ey),
        (ex, ey),
    ])

    # 策略 3: 向上绕道
    max_y = max(sy, ey) + spacing * (attempt + 1)
    strategies.append([
        (sx, sy),
        (sx, max_y),
        (ex, max_y),
        (ex, ey),
    ])

    # 策略 4: 向下绕道
    min_y = min(sy, ey) - spacing * (attempt + 1)
    strategies.append([
        (sx, sy),
        (sx, min_y),
        (ex, min_y),
        (ex, ey),
    ])

    # 策略 5: 复杂绕道（双拐点）
    mid_x = (sx + ex) / 2 + spacing * (attempt + 1) * (-1 if attempt % 2 else 1)
    mid_y = (sy + ey) / 2 + spacing * (attempt + 1) * (1 if attempt % 2 else -1)
    strategies.append([
        (sx, sy),
        (sx, mid_y),
        (mid_x, mid_y),
        (mid_x, ey),
        (ex, ey),
    ])

    # 检查每个策略
    for path in strategies:
        if not _path_has_collision(path, obstacles, margin):
            return path

    return None


def calculate_routes(root: Node, routing_config: dict) -> List[Connection]:
    """
    计算所有连线路径。
    支持 route_style: "orthogonal"（默认）或 "straight"。
    line_spacing: 正交路由的最小间距（默认 10）。
    obstacle_margin: 避障时的安全距离（默认 5）。
    enable_obstacle_avoidance: 是否启用避障（默认 True）。
    max_avoidance_attempts: 最大绕到尝试次数（默认 5）。
    """
    route_style = routing_config.get("route_style", "orthogonal")
    line_spacing = routing_config.get("line_spacing", 10)
    obstacle_margin = routing_config.get("obstacle_margin", 5)
    enable_avoidance = routing_config.get("enable_obstacle_avoidance", True)
    max_attempts = routing_config.get("max_avoidance_attempts", 5)

    logger.debug(f"路由配置: style={route_style}, spacing={line_spacing}, avoidance={enable_avoidance}")

    connections = []

    if not isinstance(root, Panel):
        return connections

    # 收集障碍物
    obstacles = _collect_obstacles(root) if enable_avoidance else []
    logger.debug(f"收集到 {len(obstacles)} 个障碍物")

    for idx, child in enumerate(root.children, 1):
        # 查找端口
        from_port = _find_port(root, PortDirection.OUT)
        to_port = _find_port(child, PortDirection.IN)

        if from_port and to_port:
            start = _port_abs_pos(root, from_port)
            end = _port_abs_pos(child, to_port)
            logger.debug(f"连接 {idx}: 使用端口 {from_port} -> {to_port}")
        else:
            # 回退：使用节点中心（兼容无端口的情况）
            start = (root.x + root.width / 2, root.y - root.height)
            end = (child.x + child.width / 2, child.y)
            logger.debug(f"连接 {idx}: 无端口，使用节点中心")

        # 排除当前连接的两个节点作为障碍物
        exclude_ids = {root.id, child.id}
        current_obstacles = [o for o in obstacles if (o.exclude_id is None or o.exclude_id not in exclude_ids)] if enable_avoidance else []

        used_avoidance = False
        if route_style == "straight":
            path = [start, end]
            # 直线避障
            if enable_avoidance and _path_has_collision(path, current_obstacles, obstacle_margin):
                used_avoidance = True
                # 尝试正交路径
                style = _route_style_for_nodes(root, child)
                if style == "vh":
                    path = _orthogonal_path_vh(start, end, line_spacing)
                else:
                    path = _orthogonal_path_hv(start, end, line_spacing)
                # 如果还有碰撞，尝试绕道
                if _path_has_collision(path, current_obstacles, obstacle_margin):
                    for attempt in range(max_attempts):
                        alt_path = _try_alternative_route(start, end, current_obstacles, line_spacing, obstacle_margin, attempt)
                        if alt_path:
                            path = alt_path
                            logger.debug(f"连接 {idx}: 使用绕道策略 {attempt}")
                            break
        else:
            # 正交路由
            style = _route_style_for_nodes(root, child)
            if style == "vh":
                path = _orthogonal_path_vh(start, end, line_spacing)
            else:
                path = _orthogonal_path_hv(start, end, line_spacing)

            # 避障
            if enable_avoidance and _path_has_collision(path, current_obstacles, obstacle_margin):
                used_avoidance = True
                # 尝试另一种正交风格
                if style == "vh":
                    path2 = _orthogonal_path_hv(start, end, line_spacing)
                else:
                    path2 = _orthogonal_path_vh(start, end, line_spacing)

                if not _path_has_collision(path2, current_obstacles, obstacle_margin):
                    path = path2
                    logger.debug(f"连接 {idx}: 切换正交风格")
                else:
                    # 尝试绕道策略
                    for attempt in range(max_attempts):
                        alt_path = _try_alternative_route(start, end, current_obstacles, line_spacing, obstacle_margin, attempt)
                        if alt_path:
                            path = alt_path
                            logger.debug(f"连接 {idx}: 使用绕道策略 {attempt}")
                            break

        if used_avoidance:
            logger.debug(f"连接 {idx}: 应用了避障")

        connections.append(Connection(root, child, path, from_port, to_port))

    logger.debug(f"路由完成，共 {len(connections)} 条连接")
    return connections
