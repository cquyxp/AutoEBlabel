"""
测试工程校核模块（整改后）
验证：优先读取新字段、旧字段 fallback、结果写回节点、选择性校核单位修正
"""
import pytest
from src.model_builder import Circuit, Panel, NodeType, Feeder, Spare
from src.engineering_checker import (
    check_design_node,
    check_panel_incomer,
    check_project_systems,
    _get_node_final_breaker,
    _get_node_final_cable,
    _get_node_calculated_current
)
from src.load_calculator import calculate_short_circuit_current


@pytest.fixture
def sample_circuit():
    """创建一个示例回路节点，包含新字段"""
    circuit = Circuit(
        id="C1",
        type=NodeType.CIRCUIT,
        design_load_kw=5.0,
        demand_factor=0.8,
        power_factor=0.9,
        breaker_model="NSX100N/63A",  # 旧字段
        cable="YJV-5x16",  # 旧字段
        breaker_current=12.3,  # 旧字段
        cable_length_m=50.0
    )
    # 添加新字段（模拟 AI-1 和 AI-2 的写入）
    circuit.auto_breaker = {"model": "NSX100N/63A", "In": 63.0, "Icu": 25.0, "Iop": 630.0}
    circuit.auto_cable = {"model": "YJV-5x16", "section_mm2": 16.0, "ampacity": 80.0}
    circuit.manual_override = {}
    circuit.final_breaker = {"model": "NSX100N/80A", "In": 80.0, "Icu": 25.0, "Iop": 800.0}
    circuit.final_cable = {"model": "YJV-5x25", "section_mm2": 25.0, "ampacity": 105.0}
    circuit.calculated_current_a = 12.3
    return circuit


@pytest.fixture
def sample_feeder():
    """创建一个示例馈线节点，包含新字段"""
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
    feeder.final_breaker = {"model": "NSX100N/63A", "In": 63.0, "Icu": 25.0, "Iop": 630.0}
    feeder.final_cable = {"model": "YJV-5x16", "section_mm2": 16.0, "ampacity": 80.0}
    feeder.calculated_current_a = 37.65
    return feeder


@pytest.fixture
def sample_panel(sample_circuit, sample_feeder):
    """创建一个示例配电箱，包含新字段"""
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
    panel.final_incomer_breaker = {"model": "MT16H1", "In": 160.0, "Icu": 35.0, "Iop": 1600.0}
    panel.final_incomer_cable = {"model": "YJV-4x95", "section_mm2": 95.0, "ampacity": 260.0}
    panel.children = [sample_feeder, sample_circuit]
    return panel


@pytest.fixture
def calc_config():
    return {
        "transformer": {"Sn_kVA": 630, "Uk_percent": 4.0},
        "system": {"Zsource_ohms": 0.005},
        "use_engineering_mode": True
    }


class TestGetNodeFinalBreaker:
    def test_priority_new_field(self, sample_circuit):
        """优先读取 final_breaker 新字段"""
        fb = _get_node_final_breaker(sample_circuit)
        assert fb["model"] == "NSX100N/80A"  # 来自 final_breaker
        assert fb["In"] == 80.0

    def test_fallback_to_old_field(self):
        """新字段不存在时 fallback 到 breaker_model"""
        circuit = Circuit(id="C2", type=NodeType.CIRCUIT)
        circuit.breaker_model = "C16"
        fb = _get_node_final_breaker(circuit)
        assert fb["model"] == "C16"

    def test_empty_result(self):
        circuit = Circuit(id="C3", type=NodeType.CIRCUIT)
        fb = _get_node_final_breaker(circuit)
        assert fb == {}


class TestGetNodeFinalCable:
    def test_priority_new_field(self, sample_circuit):
        fc = _get_node_final_cable(sample_circuit)
        assert fc["model"] == "YJV-5x25"  # 来自 final_cable
        assert fc["section_mm2"] == 25.0

    def test_fallback_to_old_field(self):
        circuit = Circuit(id="C2", type=NodeType.CIRCUIT)
        circuit.cable = "YJV-3x2.5"
        fc = _get_node_final_cable(circuit)
        assert fc["model"] == "YJV-3x2.5"


class TestGetNodeCalculatedCurrent:
    def test_priority_new_field(self, sample_circuit):
        Ic = _get_node_calculated_current(sample_circuit)
        assert Ic == 12.3  # 来自 calculated_current_a

    def test_fallback_to_old_field(self):
        circuit = Circuit(id="C2", type=NodeType.CIRCUIT)
        circuit.breaker_current = 9.1
        Ic = _get_node_calculated_current(circuit)
        assert Ic == 9.1


class TestCheckDesignNode:
    def test_checks_returned(self, sample_circuit, calc_config):
        result = check_design_node(sample_circuit, calc_config)
        assert "checks" in result
        assert "check_summary" in result
        assert len(result["checks"]) >= 4

    def test_result_written_back(self, sample_circuit, calc_config):
        """校核结果写回 node.checks 和 node.check_summary"""
        check_design_node(sample_circuit, calc_config)
        assert hasattr(sample_circuit, "checks")
        assert hasattr(sample_circuit, "check_summary")
        assert len(sample_circuit.checks) >= 4

    def test_reads_final_breaker(self, sample_circuit, calc_config, monkeypatch):
        """验证读取的是 final_breaker 而非 breaker_model"""
        # 修改 final_breaker 使其不通过校核
        sample_circuit.final_breaker = {"model": "C10", "In": 10.0, "Icu": 6.0, "Iop": 100.0}
        result = check_design_node(sample_circuit, calc_config)
        # 应该基于 final_breaker.In=10.0 进行校核
        Ic_check = next(c for c in result["checks"] if c["check_id"] == "breaker_Ic")
        assert "10.0A" in Ic_check["actual"]  # 应该显示 In=10.0A

    def test_fallback_when_no_final_breaker(self, calc_config):
        """没有 final_breaker 时 fallback 到 breaker_model"""
        circuit = Circuit(id="C4", type=NodeType.CIRCUIT)
        circuit.breaker_model = "C16"
        circuit.breaker_current = 12.3
        result = check_design_node(circuit, calc_config)
        assert len(result["checks"]) >= 4


class TestCheckPanelIncomer:
    def test_panel_checks(self, sample_panel, calc_config):
        result = check_panel_incomer(sample_panel, sample_panel.children, calc_config)
        assert "checks" in result
        assert len(result["checks"]) >= 3

    def test_result_written_back(self, sample_panel, calc_config):
        check_panel_incomer(sample_panel, sample_panel.children, calc_config)
        assert hasattr(sample_panel, "checks")
        assert hasattr(sample_panel, "check_summary")

    def test_selectivity_unit_fix(self, sample_panel, sample_circuit, sample_feeder, calc_config, monkeypatch):
        """验证选择性校核单位修正：比较 Iop（A）而非 Icu（kA）"""
        # 设置进线断路器 Iop=1600A
        sample_panel.final_incomer_breaker = {"model": "MT16H1", "In": 160.0, "Icu": 35.0, "Iop": 1600.0}
        # 子节点 Iop=630A < 1600A，应该通过
        sample_feeder.final_breaker = {"model": "NSX100N/63A", "In": 63.0, "Icu": 25.0, "Iop": 630.0}
        sample_circuit.final_breaker = {"model": "NSX100N/80A", "In": 80.0, "Icu": 25.0, "Iop": 800.0}

        result = check_panel_incomer(sample_panel, sample_panel.children, calc_config)
        selectivity_check = next((c for c in result["checks"] if c["check_id"] == "selectivity"), None)
        assert selectivity_check is not None
        assert selectivity_check["passed"] is True
        # 验证比较的是 Iop（A）而非 Icu（kA）
        assert "Iop" in selectivity_check["requirement"]

    def test_selectivity_fail(self, sample_panel, sample_feeder, calc_config):
        """选择性校核失败的情况"""
        sample_panel.final_incomer_breaker = {"model": "MT16H1", "In": 160.0, "Icu": 35.0, "Iop": 1600.0}
        # 子节点 Iop=2000A > 1600A，应该失败
        sample_feeder.final_breaker = {"model": "BigBreaker", "In": 200.0, "Icu": 50.0, "Iop": 2000.0}

        result = check_panel_incomer(sample_panel, [sample_feeder], calc_config)
        selectivity_check = next((c for c in result["checks"] if c["check_id"] == "selectivity"), None)
        assert selectivity_check is not None
        assert selectivity_check["passed"] is False


class TestCheckProjectSystems:
    def test_project_checks(self, sample_panel, calc_config):
        systems = [sample_panel]
        result = check_project_systems(systems, calc_config)
        assert "issues" in result
        assert "summary" in result
        assert "node_checks" in result
        assert "panel_checks" in result
        assert result["summary"]["total_systems"] == 1

    def test_node_checks_written(self, sample_panel, calc_config):
        systems = [sample_panel]
        result = check_project_systems(systems, calc_config)
        assert sample_panel.id in result["panel_checks"]
        assert sample_panel.children[0].id in result["node_checks"]
