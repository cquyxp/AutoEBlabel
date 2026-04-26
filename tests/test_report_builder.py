"""
测试报告构建器模块（整改后）
验证：读取新字段 auto_breaker/auto_cable/manual_override/final_breaker/final_cable/checks
验证：根节点查找逻辑
"""
import pytest
from datetime import datetime
from src.model_builder import Panel, Circuit, Feeder, Spare, NodeType
from src.report_builder import (
    build_project_report,
    save_report,
    _build_design_node_result,
    _build_panel_result,
    _find_roots,
    _get_manual_override
)


@pytest.fixture
def sample_circuit():
    """示例回路节点，包含新字段"""
    circuit = Circuit(
        id="C1",
        type=NodeType.CIRCUIT,
        design_load_kw=5.0,
        demand_factor=0.8,
        power_factor=0.9,
        breaker_model="NSX100N/63A",
        cable="YJV-5x16",
        breaker_current=12.3,
        adopted_load_kw=4.0
    )
    # 添加新字段（模拟 AI-1 和 AI-2 的写入）
    circuit.auto_breaker = {"model": "NSX100N/63A", "In": 63.0, "Icu": 25.0, "Iop": 630.0}
    circuit.auto_cable = {"model": "YJV-5x16", "section_mm2": 16.0, "ampacity": 80.0}
    circuit.manual_override = {"breaker_model": "NSX100N/80A", "cable": "YJV-5x25", "override_source": "overrides_C1.json"}
    circuit.final_breaker = {"model": "NSX100N/80A", "In": 80.0, "Icu": 25.0, "Iop": 800.0}
    circuit.final_cable = {"model": "YJV-5x25", "section_mm2": 25.0, "ampacity": 105.0}
    circuit.calculated_current_a = 12.3
    circuit.checks = [
        {"check_id": "breaker_Ic", "passed": True},
        {"check_id": "voltage_drop", "passed": True}
    ]
    circuit.check_summary = {"all_passed": True, "error_count": 0, "warning_count": 0}
    return circuit


@pytest.fixture
def sample_feeder():
    """示例馈线节点，包含新字段"""
    feeder = Feeder(
        id="F-AL-1",
        type=NodeType.FEEDER,
        target_panel="AL-1",
        design_capacity_kw=30.0,
        adopted_load_kw=22.3,
        breaker_model="NSX100N/63A",
        cable="YJV-5x16",
        breaker_current=37.65
    )
    feeder.auto_breaker = {"model": "NSX100N/63A", "In": 63.0, "Icu": 25.0, "Iop": 630.0}
    feeder.auto_cable = {"model": "YJV-5x16", "section_mm2": 16.0, "ampacity": 80.0}
    feeder.manual_override = {}
    feeder.final_breaker = {"model": "NSX100N/63A", "In": 63.0, "Icu": 25.0, "Iop": 630.0}
    feeder.final_cable = {"model": "YJV-5x16", "section_mm2": 16.0, "ampacity": 80.0}
    feeder.calculated_current_a = 37.65
    feeder.checks = [{"check_id": "breaker_Ic", "passed": True}]
    feeder.check_summary = {"all_passed": True, "error_count": 0, "warning_count": 0}
    return feeder


@pytest.fixture
def sample_panel(sample_circuit, sample_feeder):
    """示例配电箱，包含新字段"""
    panel = Panel(
        id="AP-1",
        type=NodeType.PANEL,
        system_id="DEFAULT"
    )
    panel.calculated = {
        "incomer_breaker": "MT16H1",
        "incomer_cable": "YJV-4x95",
        "total_load_kw": 37.5,
        "incomer_current_a": 56.8
    }
    panel.auto_incomer_breaker = {"model": "MT16H1", "In": 160.0, "Icu": 35.0, "Iop": 1600.0}
    panel.auto_incomer_cable = {"model": "YJV-4x95", "section_mm2": 95.0, "ampacity": 260.0}
    panel.final_incomer_breaker = {"model": "MT16H1", "In": 160.0, "Icu": 35.0, "Iop": 1600.0}
    panel.final_incomer_cable = {"model": "YJV-4x95", "section_mm2": 95.0, "ampacity": 260.0}
    panel.checks = [{"check_id": "incomer_breaker_Ic", "passed": True}]
    panel.check_summary = {"all_passed": True, "error_count": 0, "warning_count": 0}
    panel.children = [sample_feeder, sample_circuit]
    return panel


class TestBuildDesignNodeResult:
    def test_circuit_result_with_new_fields(self, sample_circuit):
        """验证读取新字段 auto_breaker/auto_cable/final_breaker/final_cable"""
        result = _build_design_node_result(sample_circuit)
        assert result["node_id"] == "C1"
        assert result["node_type"] == "circuit"
        # 验证读取了 auto_breaker
        assert result["auto_breaker"]["model"] == "NSX100N/63A"
        assert result["auto_breaker"]["In"] == 63.0
        # 验证读取了 auto_cable
        assert result["auto_cable"]["model"] == "YJV-5x16"
        # 验证读取了 final_breaker
        assert result["final_breaker"]["model"] == "NSX100N/80A"
        # 验证读取了 final_cable
        assert result["final_cable"]["model"] == "YJV-5x25"
        # 验证读取了 manual_override
        assert result["manual_override"] != {}
        assert result["manual_override"]["breaker_model"] == "NSX100N/80A"
        # 验证读取了 checks
        assert len(result["checks"]) == 2

    def test_feeder_result_with_new_fields(self, sample_feeder):
        result = _build_design_node_result(sample_feeder)
        assert result["node_id"] == "F-AL-1"
        assert result["node_type"] == "feeder"
        assert result["auto_breaker"]["model"] == "NSX100N/63A"
        assert result["final_breaker"]["model"] == "NSX100N/63A"

    def test_fallback_without_new_fields(self):
        """没有新字段时 fallback 到旧字段"""
        circuit = Circuit(id="C2", type=NodeType.CIRCUIT)
        circuit.breaker_model = "C16"
        circuit.cable = "YJV-3x2.5"
        circuit.breaker_current = 9.1
        result = _build_design_node_result(circuit)
        # fallback: auto_breaker 应该从 breaker_model 获取
        assert "auto_breaker" in result


class TestBuildPanelResult:
    def test_panel_result_with_new_fields(self, sample_panel, sample_circuit, sample_feeder):
        result = _build_panel_result(sample_panel)
        assert result["panel_id"] == "AP-1"
        assert len(result["children"]) == 2
        # 验证读取了 final_incomer_breaker
        assert result["final_incomer_breaker"]["model"] == "MT16H1"
        # 验证读取了 final_incomer_cable
        assert result["final_incomer_cable"]["model"] == "YJV-4x95"
        # 验证读取了 checks
        assert len(result["checks"]) == 1

    def test_manual_override_not_empty(self, sample_panel):
        """验证 manual_incomer_override 从节点读取"""
        sample_panel.manual_incomer_override = {"breaker_model": "MT20H1"}
        result = _build_panel_result(sample_panel)
        # manual_incomer_override 应该不为空
        assert result.get("manual_incomer_override", {}) != {}


class TestFindRoots:
    def test_single_root(self, sample_panel):
        """单根系统"""
        roots = _find_roots([sample_panel])
        assert sample_panel.id in roots

    def test_multi_root(self):
        """多根系统"""
        panel1 = Panel(id="AP-1", type=NodeType.PANEL)
        panel2 = Panel(id="AP-2", type=NodeType.PANEL)
        # panel2 是 panel1 的子节点（在 children 中）
        panel1.children = [panel2]
        roots = _find_roots([panel1, panel2])
        assert "AP-1" in roots
        assert "AP-2" not in roots

    def test_no_reference(self):
        """没有引用关系，每个都是根"""
        panel1 = Panel(id="AP-1", type=NodeType.PANEL)
        panel2 = Panel(id="AP-2", type=NodeType.PANEL)
        roots = _find_roots([panel1, panel2])
        assert "AP-1" in roots
        assert "AP-2" in roots


class TestBuildProjectReport:
    def test_with_new_fields(self, sample_panel):
        """验证报告包含新字段"""
        systems = [sample_panel]
        report = build_project_report(
            {"project_name": "测试项目"},
            systems
        )
        assert report["project_name"] == "测试项目"
        assert len(report["systems"]) == 1
        sys0 = report["systems"][0]
        # 验证子节点包含新字段
        children = sys0["children"]
        assert len(children) >= 2
        # 至少有一个子节点有非空 manual_override（Circuit C1 有设置）
        manual_overrides = [c["manual_override"] for c in children if c["manual_override"] != {}]
        assert len(manual_overrides) > 0, "至少有一个子节点的 manual_override 不为空"

    def test_roots_from_topology(self, sample_panel):
        """验证根节点来自拓扑查找而非 parent_id"""
        sample_panel.parent_id = "something"  # 即使设置了 parent_id
        systems = [sample_panel]
        report = build_project_report({}, systems)
        # 根节点应该通过拓扑查找，而非 parent_id is None
        assert sample_panel.id in report["roots"]

    def test_with_project_checks(self, sample_panel):
        project_checks = {
            "issues": [{"level": "warning", "message": "测试问题"}],
            "summary": {
                "total_systems": 1,
                "success_count": 1,
                "failed_count": 0,
                "error_count": 0,
                "warning_count": 1
            },
            "node_checks": {},
            "panel_checks": {}
        }
        systems = [sample_panel]
        report = build_project_report({}, systems, project_checks)
        assert len(report["issues"]) == 1
        assert report["summary"]["warning_count"] == 1


class TestSaveReport:
    def test_save_and_load(self, tmp_path, sample_panel):
        report = build_project_report({"project_name": "测试"}, [sample_panel])
        output_file = tmp_path / "report.json"
        save_report(report, str(output_file))
        assert output_file.exists()
        import json
        with open(output_file, "r", encoding="utf-8") as f:
            loaded = json.load(f)
        assert loaded["project_name"] == "测试"
