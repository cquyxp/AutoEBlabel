"""
全项目供电拓扑管理。

构建 panel-feeder 关系图，提供拓扑排序：
- 自底向上（负荷汇总）：末端 → 总配
- 自顶向下（约束传播）：总配 → 末端
"""

from typing import Dict, List, Optional, Set
import json
import os

from .model_builder import ModelBuilder, Node, Panel, Feeder, Reference


class ProjectGraph:
    """
    全项目配电拓扑。

    属性：
        panels: dict[panel_id, Panel]
        feeders: dict[feeder_id, Feeder]  # 所有 feeder 节点
        panel_feeders: dict[panel_id, List[Feeder]]  # 某 panel 的所有 feeder 出线
        panel_children: dict[panel_id, List[str]]  # panel_id 供电的下游 panel id 列表
        panel_parents: dict[panel_id, List[str]]  # panel_id 的上游 panel id 列表
    """

    def __init__(self, project_root: str):
        self.project_root = project_root
        self.panels: Dict[str, Panel] = {}
        self.feeders: Dict[str, Feeder] = {}
        self.panel_feeders: Dict[str, List[Feeder]] = {}
        self.panel_children: Dict[str, List[str]] = {}  # panel_id -> 下游 panel ids
        self.panel_parents: Dict[str, List[str]] = {}  # panel_id -> 上游 panel ids
        self._panel_cache: Dict[str, Panel] = {}

    def load(self):
        """从 project.json 加载所有系统，构建拓扑关系"""
        project_file = os.path.join(self.project_root, "project.json")
        with open(project_file, 'r', encoding='utf-8') as f:
            project_data = json.load(f)

        # 读取可选的 distribution_systems（预留）
        self.distribution_systems = project_data.get("distribution_systems", [])

        # 第一遍：加载所有 panel，读取 system_id
        id_mismatch_warnings = []
        for sys_info in project_data.get("systems", []):
            sys_id = sys_info.get("id", "")
            sys_file = sys_info.get("file", "")
            system_id = sys_info.get("system_id", "DEFAULT")  # 预留字段，默认 DEFAULT
            sys_path = os.path.join(self.project_root, sys_file)
            if not os.path.exists(sys_path):
                continue
            with open(sys_path, 'r', encoding='utf-8') as f:
                sys_data = json.load(f)
            node = ModelBuilder.from_json(sys_data, self.project_root, panel_cache=self._panel_cache)
            if isinstance(node, Panel):
                # 读取 system_id（预留字段）
                node.system_id = system_id

                # 一致性校验：system.id 应与 panel.id 一致
                if sys_id != node.id:
                    id_mismatch_warnings.append(
                        f"system.id='{sys_id}' 与 panel.id='{node.id}' 不一致，使用 system.id 作为 key"
                    )
                self.panels[sys_id] = node
                self.panel_feeders[sys_id] = []
                self.panel_children[sys_id] = []
                self.panel_parents[sys_id] = []

        # 输出一致性校验结果
        for msg in id_mismatch_warnings:
            print(f"[ProjectGraph WARNING] {msg}")

        # 第二遍：提取 feeder，建立父子关系
        for panel in self.panels.values():
            self._extract_feeders(panel)

    def get_roots(self) -> List[str]:
        """
        获取所有根节点（入度为 0 的 panel）。
        支持多棵树的森林结构，不假设只有一个 root。
        """
        roots = []
        for pid, parents in self.panel_parents.items():
            if not parents:  # 无上游，即为根
                roots.append(pid)
        return roots

    def _extract_feeders(self, panel: Panel):
        """递归提取 panel 下所有 feeder，建立拓扑关系"""
        for child in panel.children:
            if isinstance(child, Feeder):
                self.feeders[child.id] = child
                self.panel_feeders[panel.id].append(child)
                # 建立拓扑关系：panel -> feeder -> target
                target = child.target_panel
                if target:
                    # panel_children[panel.id] = panel 供电的下游面板列表
                    if panel.id not in self.panel_children:
                        self.panel_children[panel.id] = []
                    if target not in self.panel_children[panel.id]:
                        self.panel_children[panel.id].append(target)
                    # panel_parents[target] = target 的上游面板列表
                    if target not in self.panel_parents:
                        self.panel_parents[target] = []
                    if panel.id not in self.panel_parents[target]:
                        self.panel_parents[target].append(panel.id)
            elif isinstance(child, Reference):
                target = child.ref_system_id
                if target and target in self.panels:
                    if target not in self.panel_parents:
                        self.panel_parents[target] = []
                    if panel.id not in self.panel_parents[target]:
                        self.panel_parents[target].append(panel.id)
            elif isinstance(child, Panel):
                self._extract_feeders(child)
            # 递归处理子节点
            if hasattr(child, 'children') and child.children:
                self._extract_feeders(child)

    def get_panel(self, panel_id: str) -> Optional[Panel]:
        return self.panels.get(panel_id)

    def get_feeders_for_panel(self, panel_id: str) -> List[Feeder]:
        return self.panel_feeders.get(panel_id, [])

    def get_downstream_panels(self, panel_id: str) -> List[str]:
        """获取 panel 通过 feeder 供电的下游 panel id 列表"""
        return self.panel_children.get(panel_id, [])

    def get_upstream_panels(self, panel_id: str) -> List[str]:
        """获取供电给此 panel 的上游 panel id 列表"""
        return self.panel_parents.get(panel_id, [])

    def topological_sort_bottom_up(self) -> List[str]:
        """
        自底向上拓扑排序（负荷汇总方向）。
        末端配电箱（无下游）先处理，总配最后处理。
        使用 Kahn 算法：出度为 0 的是末端，先处理。
        """
        # 计算出度：每个 panel 有多少个下游
        out_degree: Dict[str, int] = {}
        for pid in self.panels:
            out_degree[pid] = len(self.panel_children.get(pid, []))

        # 出度为 0 的是末端（无下游），先处理
        queue = [pid for pid in self.panels if out_degree[pid] == 0]
        order = []

        while queue:
            pid = queue.pop(0)
            order.append(pid)
            # pid 处理完后，减少其上游 panel 的出度
            for upstream_pid in self.panel_parents.get(pid, []):
                out_degree[upstream_pid] -= 1
                if out_degree[upstream_pid] == 0:
                    queue.append(upstream_pid)

        return order

    def topological_sort_top_down(self) -> List[str]:
        """
        自顶向下拓扑排序（约束传播方向）。
        总配（无上游）先处理，末端最后处理。
        使用 Kahn 算法：入度为 0 的是总配，先处理。
        """
        # 计算入度：每个 panel 有多少个上游
        in_degree: Dict[str, int] = {}
        for pid in self.panels:
            in_degree[pid] = len(self.panel_parents.get(pid, []))

        # 入度为 0 的是总配（无上游），先处理
        queue = [pid for pid in self.panels if in_degree[pid] == 0]
        order = []

        while queue:
            pid = queue.pop(0)
            order.append(pid)
            # pid 处理完后，减少其下游 panel 的入度
            for downstream_pid in self.panel_children.get(pid, []):
                in_degree[downstream_pid] -= 1
                if in_degree[downstream_pid] == 0:
                    queue.append(downstream_pid)

        return order

    def has_cycle(self) -> bool:
        """检测是否存在循环供电"""
        visited = set()
        rec_stack = set()

        def dfs(pid):
            visited.add(pid)
            rec_stack.add(pid)
            for child_pid in self.panel_children.get(pid, []):
                if child_pid not in visited:
                    if dfs(child_pid):
                        return True
                elif child_pid in rec_stack:
                    return True
            rec_stack.remove(pid)
            return False

        for pid in self.panels:
            if pid not in visited:
                if dfs(pid):
                    return True
        return False

    def get_all_node_ids(self) -> Set[str]:
        """获取所有节点 ID（panels + feeders + circuits + spares）"""
        ids = set()
        ids.update(self.panels.keys())
        ids.update(self.feeders.keys())
        for panel in self.panels.values():
            self._collect_ids(panel, ids)
        return ids

    def _collect_ids(self, node: Node, ids: Set[str]):
        ids.add(node.id)
        for child in node.children:
            self._collect_ids(child, ids)
