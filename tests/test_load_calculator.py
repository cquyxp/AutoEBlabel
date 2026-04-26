"""
测试负荷计算和选型
"""
import math
import pytest

from src.model_builder import Panel, Circuit, Reference, NodeType
from src.load_calculator import (
    calculate_loads,
    auto_select_breaker,
    auto_select_cable,
)


def _make_calc_config():
    """返回与 configs/calc_default.json 一致的配置"""
    return {
        "categories": {
            "lighting": {
                "demand_factor_default": 0.8,
                "power_factor_default": 0.9,
                "voltage": 220,
            },
            "socket": {
                "demand_factor_default": 0.6,
                "power_factor_default": 0.85,
                "voltage": 220,
            },
            "power": {
                "demand_factor_default": 0.9,
                "power_factor_default": 0.8,
                "voltage": 380,
            },
        },
        "breaker_sizing": {
            "tolerance": 1.1,
            "standard_ratings": [6, 10, 16, 20, 25, 32, 40, 50, 63, 80, 100],
        },
        "use_engineering_mode": True,
        "transformer": {
            "Sn_kVA": 630,
            "Uk_percent": 4.0,
            "UkV_secondary": 0.4
        },
        "system": {
            "Zsource_ohms": 0.005
        },
        "cable_sizing": {
            "correction_factor": 0.8
        }
    }


def _empty_overrides():
    return {"overrides": {}}


def _make_panel_with_circuits(circuits):
    """快速构建包含指定回路的 Panel"""
    panel = Panel(id="P1", type=NodeType.PANEL)
    for c in circuits:
        panel.children.append(c)
    return panel


class TestAutoSelectBreaker:

    def test_small_current_selects_c6(self):
        result = auto_select_breaker(1.0, _make_calc_config())
        assert result == "C6"

    def test_exact_rating_match(self):
        """电流恰好等于某个标准评级时，选该等级"""
        result = auto_select_breaker(14.5, _make_calc_config())
        assert result == "C16"

    def test_large_current_selects_fallback(self):
        """超出所有标准评级时，返回 C{int+10}"""
        result = auto_select_breaker(200.0, _make_calc_config())
        # 新逻辑：库中没有合适断路器时返回 C{int(current_a) + 10} = C210
        assert int(result[1:]) >= 210

    def test_zero_current(self):
        result = auto_select_breaker(0.0, _make_calc_config())
        assert result == "C6"

    def test_custom_tolerance(self):
        config = _make_calc_config()
        config["breaker_sizing"]["tolerance"] = 1.0
        result = auto_select_breaker(10.0, config)
        assert result == "C10"

    def test_empty_config_uses_defaults(self):
        """空配置时使用代码中的默认标准评级列表"""
        result = auto_select_breaker(5.0, {})
        assert result == "C6"


class TestAutoSelectCable:

    def test_cable_le_10a(self):
        assert auto_select_cable(5.0, {}) == "BV-3×2.5"

    def test_cable_le_16a(self):
        # 12A < 2.5mm²载流量 19.2A (24*0.8)，选 BV-3×2.5
        assert auto_select_cable(12.0, {}) == "BV-3×2.5"

    def test_cable_le_25a(self):
        # 20A → 25.6A ≥ 20A → BV-3×4
        assert auto_select_cable(20.0, {}) == "BV-3×4"

    def test_cable_le_40a(self):
        # 30A → 33.6A ≥ 30A → BV-3×6
        assert auto_select_cable(30.0, {}) == "BV-3×6"

    def test_cable_le_63a(self):
        # 50A → 64A ≥ 50A → BV-5×16
        assert auto_select_cable(50.0, {}) == "BV-5×16"

    def test_cable_gt_63a(self):
        # 70A → YJV-5×16 (76A) 是第一个满足条件的
        assert auto_select_cable(70.0, {}) == "YJV-5×16"

    def test_cable_boundary_10(self):
        # 10A → 19.2A ≥ 10A → BV-3×2.5
        assert auto_select_cable(10.0, {}) == "BV-3×2.5"

    def test_cable_boundary_16(self):
        # 16A → 19.2A ≥ 16A → BV-3×2.5
        assert auto_select_cable(16.0, {}) == "BV-3×2.5"

    def test_cable_zero_current(self):
        assert auto_select_cable(0.0, {}) == "BV-3×2.5"

    def test_cable_very_large_current(self):
        # 500A → 选最大可用 YJV-5×50 (148A)
        assert auto_select_cable(500.0, {}) == "YJV-5×50"


class TestCalculateCircuit:

    def test_single_phase_circuit(self):
        c = Circuit(id="C1", type=NodeType.CIRCUIT, load=5.0,
                    category="lighting", phase="L1")
        panel = _make_panel_with_circuits([c])
        calculate_loads(panel, _make_calc_config(), _empty_overrides())
        assert c.breaker_current > 20.0
        assert c.breaker_model != ""
        assert c.cable != ""

    def test_zero_load_circuit(self):
        c = Circuit(id="C1", type=NodeType.CIRCUIT, load=0.0,
                    category="lighting")
        panel = _make_panel_with_circuits([c])
        calculate_loads(panel, _make_calc_config(), _empty_overrides())
        assert c.breaker_current == 0.0
        assert c.breaker_model != ""

    def test_demand_factor_filled_from_config(self):
        """回路 demand_factor=0 时，从配置填充默认值"""
        c = Circuit(id="C1", type=NodeType.CIRCUIT, load=3.0,
                    category="lighting", demand_factor=0.0, power_factor=0.0)
        panel = _make_panel_with_circuits([c])
        calculate_loads(panel, _make_calc_config(), _empty_overrides())
        assert c.demand_factor == 0.8
        assert c.power_factor == 0.9

    def test_custom_demand_factor_preserved(self):
        """回路已有 demand_factor 时，不被配置覆盖"""
        c = Circuit(id="C1", type=NodeType.CIRCUIT, load=3.0,
                    category="lighting", demand_factor=0.5, power_factor=0.7)
        panel = _make_panel_with_circuits([c])
        calculate_loads(panel, _make_calc_config(), _empty_overrides())
        assert c.demand_factor == 0.5
        assert c.power_factor == 0.7

    def test_auto_select_populated_when_no_override(self):
        c = Circuit(id="C1", type=NodeType.CIRCUIT, load=5.0,
                    category="lighting")
        panel = _make_panel_with_circuits([c])
        calculate_loads(panel, _make_calc_config(), _empty_overrides())
        assert c.breaker_model.startswith("C")
        assert c.cable.startswith("BV") or c.cable.startswith("YJV")


class TestCalculatePanel:

    def test_panel_total_load_from_circuits(self):
        c1 = Circuit(id="C1", type=NodeType.CIRCUIT, load=5.0,
                     category="lighting", demand_factor=0.8)
        c2 = Circuit(id="C2", type=NodeType.CIRCUIT, load=8.0,
                     category="socket", demand_factor=0.6)
        panel = _make_panel_with_circuits([c1, c2])
        calculate_loads(panel, _make_calc_config(), _empty_overrides())
        expected_total = 5.0 * 0.8 + 8.0 * 0.6
        assert abs(panel.total_load - expected_total) < 0.01

    def test_panel_total_load_includes_reference(self):
        """引用节点的 aggregated_load 直接计入，不乘需用系数"""
        c1 = Circuit(id="C1", type=NodeType.CIRCUIT, load=5.0,
                     category="lighting", demand_factor=0.8)
        ref = Reference(id="REF1", type=NodeType.REFERENCE,
                        aggregated_load=4.4)
        panel = _make_panel_with_circuits([c1, ref])
        calculate_loads(panel, _make_calc_config(), _empty_overrides())
        expected_total = 5.0 * 0.8 + 4.4
        assert abs(panel.total_load - expected_total) < 0.01

    def test_panel_calculated_fields(self):
        c1 = Circuit(id="C1", type=NodeType.CIRCUIT, load=5.0,
                     category="lighting", demand_factor=0.8)
        panel = _make_panel_with_circuits([c1])
        calculate_loads(panel, _make_calc_config(), _empty_overrides())
        assert "total_load_kw" in panel.calculated
        assert "incomer_current_a" in panel.calculated
        assert "incomer_breaker" in panel.calculated
        assert "incomer_cable" in panel.calculated

    def test_panel_empty_children(self):
        panel = Panel(id="P1", type=NodeType.PANEL)
        calculate_loads(panel, _make_calc_config(), _empty_overrides())
        assert panel.total_load == 0.0
        assert panel.calculated["total_load_kw"] == 0.0

    def test_panel_incomer_override_breaker(self):
        c1 = Circuit(id="C1", type=NodeType.CIRCUIT, load=5.0,
                     category="lighting", demand_factor=0.8)
        panel = _make_panel_with_circuits([c1])
        panel.incomer_override = {"breaker_model": "NSX100N/80A"}
        calculate_loads(panel, _make_calc_config(), _empty_overrides())
        assert panel.calculated["incomer_breaker"] == "NSX100N/80A"

    def test_panel_incomer_override_cable(self):
        c1 = Circuit(id="C1", type=NodeType.CIRCUIT, load=5.0,
                     category="lighting", demand_factor=0.8)
        panel = _make_panel_with_circuits([c1])
        panel.incomer_override = {"cable": "YJV-5×16"}
        calculate_loads(panel, _make_calc_config(), _empty_overrides())
        assert panel.calculated["incomer_cable"] == "YJV-5×16"
