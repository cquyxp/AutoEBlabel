"""
测试模型构建和引用加载
"""
import json
import pytest

from src.model_builder import (
    ModelBuilder, Node, Panel, Circuit, Reference,
    NodeType, Port, PortDirection, find_node_by_id,
)


class TestModelBuilderPanel:
    """Panel 节点构建"""

    def test_build_panel_from_minimal_data(self):
        data = {"id": "P1", "type": "panel"}
        node = ModelBuilder.from_json(data, project_root=".")
        assert isinstance(node, Panel)
        assert node.id == "P1"
        assert node.type == NodeType.PANEL
        assert node.incomer_rating == 0.0
        assert node.children == []

    def test_build_panel_with_incomer_rating(self):
        data = {"id": "P1", "type": "panel", "incomer": {"rating": 100}}
        node = ModelBuilder.from_json(data, project_root=".")
        assert isinstance(node, Panel)
        assert node.incomer_rating == 100.0

    def test_build_panel_preserves_calculated(self):
        data = {
            "id": "P1",
            "type": "panel",
            "_calculated": {"total_load_kw": 14.8, "incomer_current_a": 24.99},
        }
        node = ModelBuilder.from_json(data, project_root=".")
        assert node.calculated["total_load_kw"] == 14.8
        assert node.calculated["incomer_current_a"] == 24.99

    def test_panel_parent_id_propagated(self):
        data = {"id": "P1", "type": "panel"}
        node = ModelBuilder.from_json(data, project_root=".", parent_id="ROOT")
        assert node.parent_id == "ROOT"


class TestModelBuilderCircuit:
    """Circuit 节点构建"""

    def test_build_circuit_from_minimal_data(self):
        data = {"id": "C1", "type": "circuit"}
        node = ModelBuilder.from_json(data, project_root=".")
        assert isinstance(node, Circuit)
        assert node.id == "C1"
        assert node.type == NodeType.CIRCUIT
        assert node.load == 0.0
        assert node.phase == "L1"

    def test_build_circuit_with_all_fields(self):
        data = {
            "id": "C1",
            "type": "circuit",
            "load": 5.0,
            "category": "lighting",
            "phase": "L2",
            "description": "一层照明",
        }
        node = ModelBuilder.from_json(data, project_root=".")
        assert node.load == 5.0
        assert node.category == "lighting"
        assert node.phase == "L2"
        assert node.description == "一层照明"

    def test_circuit_default_demand_and_power_factor(self):
        """未指定 demand_factor/power_factor 时，from_json 后应为 0.0，由 _calculate_circuit 从配置填充"""
        data = {"id": "C1", "type": "circuit"}
        node = ModelBuilder.from_json(data, project_root=".")
        assert node.demand_factor == 0.0
        assert node.power_factor == 0.0


class TestModelBuilderReference:
    """Reference 节点构建与引用加载"""

    def test_build_reference_without_file(self):
        data = {"id": "REF1", "type": "reference", "ref_system": "ALE-1"}
        node = ModelBuilder.from_json(data, project_root=".")
        assert isinstance(node, Reference)
        assert node.ref_system_id == "ALE-1"
        assert node.ref_file == ""
        assert node.referenced_panel is None
        assert node.aggregated_load == 0.0

    def test_build_reference_missing_ref_file_no_exception(self, tmp_path):
        """ref_file 指向不存在的文件时，不应抛异常"""
        data = {
            "id": "REF1",
            "type": "reference",
            "ref_system": "ALE-1",
            "ref_file": "nonexistent.json",
        }
        node = ModelBuilder.from_json(data, project_root=str(tmp_path))
        assert isinstance(node, Reference)
        assert node.referenced_panel is None
        assert node.aggregated_load == 0.0

    def test_build_reference_loads_panel_from_file(self, tmp_path):
        """阶段2：不再自动加载 ref_file，由 ProjectGraph 统一管理"""
        ref_panel_data = {
            "id": "ALE-1",
            "type": "panel",
            "incomer": {"rating": 63},
            "_calculated": {"total_load_kw": 4.4},
            "children": [],
        }
        ref_file = tmp_path / "systems" / "panel_ALE-1.json"
        ref_file.parent.mkdir(parents=True, exist_ok=True)
        ref_file.write_text(json.dumps(ref_panel_data), encoding="utf-8")

        data = {
            "id": "REF_ALE1",
            "type": "reference",
            "ref_system": "ALE-1",
            "ref_file": "systems/panel_ALE-1.json",
        }
        node = ModelBuilder.from_json(data, project_root=str(tmp_path))
        assert isinstance(node, Reference)
        # 阶段2：不再自动加载，referenced_panel 应为 None
        assert node.referenced_panel is None
        assert node.aggregated_load == 0.0

    def test_build_reference_aggregated_load_defaults_zero(self, tmp_path):
        """被引用的 Panel 缺少 _calculated.total_load_kw 时，默认 0.0"""
        ref_panel_data = {
            "id": "ALE-2",
            "type": "panel",
            "_calculated": {},
            "children": [],
        }
        ref_file = tmp_path / "systems" / "panel_ALE-2.json"
        ref_file.parent.mkdir(parents=True, exist_ok=True)
        ref_file.write_text(json.dumps(ref_panel_data), encoding="utf-8")

        data = {
            "id": "REF_ALE2",
            "type": "reference",
            "ref_system": "ALE-2",
            "ref_file": "systems/panel_ALE-2.json",
        }
        node = ModelBuilder.from_json(data, project_root=str(tmp_path))
        assert node.aggregated_load == 0.0


class TestModelBuilderChildren:
    """子节点递归构建"""

    def test_panel_with_children(self):
        data = {
            "id": "P1",
            "type": "panel",
            "children": [
                {"id": "C1", "type": "circuit", "load": 3.0},
                {"id": "C2", "type": "circuit", "load": 5.0},
            ],
        }
        node = ModelBuilder.from_json(data, project_root=".")
        assert len(node.children) == 2
        assert isinstance(node.children[0], Circuit)
        assert node.children[0].load == 3.0
        assert node.children[0].parent_id == "P1"
        assert node.children[1].load == 5.0

    def test_empty_children_list(self):
        data = {"id": "P1", "type": "panel", "children": []}
        node = ModelBuilder.from_json(data, project_root=".")
        assert node.children == []

    def test_nested_panel(self):
        """Panel 嵌套 Panel"""
        data = {
            "id": "ROOT",
            "type": "panel",
            "children": [
                {
                    "id": "SUB",
                    "type": "panel",
                    "incomer": {"rating": 50},
                    "children": [],
                },
            ],
        }
        node = ModelBuilder.from_json(data, project_root=".")
        assert len(node.children) == 1
        assert isinstance(node.children[0], Panel)
        assert node.children[0].incomer_rating == 50.0


class TestFindNodeById:
    """递归查找节点"""

    def _build_sample_tree(self):
        """构建一棵简单树用于查找"""
        return ModelBuilder.from_json(
            {
                "id": "ROOT",
                "type": "panel",
                "children": [
                    {"id": "C1", "type": "circuit"},
                    {"id": "C2", "type": "circuit"},
                    {
                        "id": "SUB",
                        "type": "panel",
                        "children": [
                            {"id": "C3", "type": "circuit"},
                        ],
                    },
                ],
            },
            project_root=".",
        )

    def test_find_root(self):
        root = self._build_sample_tree()
        found = find_node_by_id(root, "ROOT")
        assert found is root

    def test_find_direct_child(self):
        root = self._build_sample_tree()
        found = find_node_by_id(root, "C1")
        assert found is not None
        assert found.id == "C1"

    def test_find_nested_child(self):
        root = self._build_sample_tree()
        found = find_node_by_id(root, "C3")
        assert found is not None
        assert found.id == "C3"

    def test_find_nonexistent_returns_none(self):
        root = self._build_sample_tree()
        assert find_node_by_id(root, "NOT_EXIST") is None

    def test_find_on_empty_tree(self):
        node = Node(id="ONLY", type=NodeType.CIRCUIT)
        assert find_node_by_id(node, "ONLY") is node
        assert find_node_by_id(node, "MISSING") is None


class TestDataclassDefaults:
    """验证数据类默认值"""

    def test_node_defaults(self):
        node = Node(id="N1", type=NodeType.CIRCUIT)
        assert node.x == 0.0
        assert node.y == 0.0
        assert node.width == 0.0
        assert node.height == 0.0
        assert node.ports == []
        assert node.children == []
        assert node.parent_id is None

    def test_panel_defaults(self):
        panel = Panel(id="P1", type=NodeType.PANEL)
        assert panel.incomer_rating == 0.0
        assert panel.total_load == 0.0
        assert panel.calculated == {}
        assert panel.incomer_override == {}

    def test_circuit_defaults(self):
        c = Circuit(id="C1", type=NodeType.CIRCUIT)
        assert c.breaker_current == 0.0
        assert c.breaker_model == ""
        assert c.cable == ""

    def test_reference_defaults(self):
        r = Reference(id="R1", type=NodeType.REFERENCE)
        assert r.ref_system_id == ""
        assert r.ref_file == ""
        assert r.referenced_panel is None
        assert r.aggregated_load == 0.0
