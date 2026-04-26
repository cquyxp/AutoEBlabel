"""
工程输入校验。

校验项目设计输入的合法性，在负荷计算前执行。
"""

from typing import List, Dict, Generator
from .model_builder import Node, Panel, Circuit, Feeder, Spare, Reference
from .project_graph import ProjectGraph


VALID_PHASES = {"L1", "L2", "L3", "3P"}
VALID_CAPACITY_MODES = {"calculated", "declared", "max", "reserve"}


class ValidationError:
    def __init__(self, node_id: str, field: str, message: str, severity: str = "error"):
        self.node_id = node_id
        self.field = field
        self.message = message
        self.severity = severity  # "error" or "warning"

    def __repr__(self):
        return f"[{self.severity.upper()}] {self.node_id}.{self.field}: {self.message}"


class ProjectValidator:
    """
    校验项目设计输入。

    使用方式：
        graph = ProjectGraph(project_root)
        graph.load()
        validator = ProjectValidator(graph)
        errors = validator.validate()
        for err in errors:
            print(err)
    """

    def __init__(self, graph: ProjectGraph):
        self.graph = graph
        self.errors: List[ValidationError] = []

    def validate(self) -> List[ValidationError]:
        """执行全部校验"""
        self.errors = []
        self._check_duplicate_ids()
        self._check_target_panel_exists()
        self._check_cycle()
        self._check_capacity_values()
        self._check_capacity_modes()
        self._check_phases()
        self._check_feeder_has_target()
        return self.errors

    def _walk(self, node: Node) -> Generator[Node, None, None]:
        """递归遍历节点树"""
        yield node
        for child in node.children:
            yield from self._walk(child)

    def _check_duplicate_ids(self):
        """检查重复 ID"""
        seen: Dict[str, str] = {}  # id -> panel_id (所在配电箱)
        for panel in self.graph.panels.values():
            for node in self._walk(panel):
                if node.id in seen:
                    self.errors.append(ValidationError(
                        node_id=node.id,
                        field="id",
                        message=f"ID 重复，已在 {seen[node.id]} 中使用",
                        severity="error"
                    ))
                else:
                    seen[node.id] = panel.id

    def _check_target_panel_exists(self):
        """检查 feeder 的 target_panel 是否存在"""
        for feeder in self.graph.feeders.values():
            if feeder.target_panel and feeder.target_panel not in self.graph.panels:
                self.errors.append(ValidationError(
                    node_id=feeder.id,
                    field="target_panel",
                    message=f"指向的配电箱 {feeder.target_panel} 不存在",
                    severity="error"
                ))

    def _check_cycle(self):
        """检查循环供电"""
        if self.graph.has_cycle():
            self.errors.append(ValidationError(
                node_id="__project__",
                field="topology",
                message="存在循环供电，请检查 feeder 关系",
                severity="error"
            ))

    def _check_capacity_values(self):
        """检查容量值合法性（非负）"""
        for panel in self.graph.panels.values():
            for node in self._walk(panel):
                if isinstance(node, Circuit):
                    if node.design_load_kw < 0:
                        self.errors.append(ValidationError(
                            node_id=node.id,
                            field="design_load_kw",
                            message="设计容量不能为负数",
                            severity="error"
                        ))
                elif isinstance(node, Feeder):
                    if node.design_capacity_kw < 0:
                        self.errors.append(ValidationError(
                            node_id=node.id,
                            field="design_capacity_kw",
                            message="设计容量不能为负数",
                            severity="error"
                        ))
                    if node.reserve_factor <= 0:
                        self.errors.append(ValidationError(
                            node_id=node.id,
                            field="reserve_factor",
                            message="预留系数必须大于 0",
                            severity="error"
                        ))
                elif isinstance(node, Spare):
                    if node.design_capacity_kw < 0:
                        self.errors.append(ValidationError(
                            node_id=node.id,
                            field="design_capacity_kw",
                            message="设计容量不能为负数",
                            severity="error"
                        ))

    def _check_capacity_modes(self):
        """检查 capacity_mode 合法性"""
        for panel in self.graph.panels.values():
            for node in self._walk(panel):
                if isinstance(node, Feeder):
                    if node.capacity_mode not in VALID_CAPACITY_MODES:
                        self.errors.append(ValidationError(
                            node_id=node.id,
                            field="capacity_mode",
                            message=f"非法容量模式 '{node.capacity_mode}'，应为 {VALID_CAPACITY_MODES}",
                            severity="error"
                        ))

    def _check_phases(self):
        """检查相位合法性"""
        for panel in self.graph.panels.values():
            for node in self._walk(panel):
                if isinstance(node, (Circuit, Spare)):
                    if node.phase not in VALID_PHASES:
                        self.errors.append(ValidationError(
                            node_id=node.id,
                            field="phase",
                            message=f"非法相位 '{node.phase}'，应为 {VALID_PHASES}",
                            severity="warning"
                        ))

    def _check_feeder_has_target(self):
        """检查 feeder 是否设置了 target_panel"""
        for feeder in self.graph.feeders.values():
            if not feeder.target_panel:
                self.errors.append(ValidationError(
                    node_id=feeder.id,
                    field="target_panel",
                    message="feeder 未设置 target_panel",
                    severity="error"
                ))

    def has_errors(self) -> bool:
        return any(e.severity == "error" for e in self.errors)

    def has_warnings(self) -> bool:
        return any(e.severity == "warning" for e in self.errors)

    def error_summary(self) -> str:
        lines = []
        errors = [e for e in self.errors if e.severity == "error"]
        warnings = [e for e in self.errors if e.severity == "warning"]
        if errors:
            lines.append(f"错误 ({len(errors)}):")
            for e in errors:
                lines.append(f"  {e}")
        if warnings:
            lines.append(f"警告 ({len(warnings)}):")
            for w in warnings:
                lines.append(f"  {w}")
        return "\n".join(lines) if lines else "校验通过，无错误。"
