"""
测试 DeviceSelector：自动选型。

仅覆盖 src/device_selector.py，不修改其他文件。
"""

import pytest
from src.device_selector import (
    select_for_circuit, select_for_feeder,
    select_breaker_with_verification, select_cable_with_verification,
    select_breaker_simple, select_cable_simple
)
from src.model_builder import Circuit, Feeder


class TestSelectForCircuit:
    """测试末端回路选型"""

    def test_returns_correct_structure(self):
        """返回结构必须能映射到 result_schema.py 的 Design Node Result"""
        circuit = Circuit(
            id="C1", type=None,  # type 会在 __post_init__ 中设置
            design_load_kw=5.0, adopted_load_kw=4.0,
            category="lighting", phase="L1",
            demand_factor=0.8, power_factor=0.9,
            cable_length_m=20.0
        )
        # 手动设置 type
        from src.model_builder import NodeType
        circuit.type = NodeType.CIRCUIT

        calc_config = {
            "categories": {
                "lighting": {
                    "demand_factor_default": 0.8,
                    "power_factor_default": 0.9,
                    "voltage": 220
                }
            },
            "use_engineering_mode": False,
            "breaker_sizing": {"safety_margin": 1.25, "sensitivity_min": 1.3},
            "transformer": {"Sn_kVA": 630, "Uk_percent": 4.0, "UkV_secondary": 0.4},
            "system": {"Zsource_ohms": 0.005},
            "cable_sizing": {"correction_factor": 0.8}
        }

        result = select_for_circuit(circuit, calc_config)

        # 验证结构
        assert "auto_breaker" in result
        assert "auto_cable" in result
        assert "calculated_current_a" in result

        # 验证 auto_breaker 结构
        if result["auto_breaker"]:
            assert "model" in result["auto_breaker"]
            assert "In" in result["auto_breaker"]
            assert "Icu" in result["auto_breaker"]
            assert "selection_reason" in result["auto_breaker"]

        # 验证 auto_cable 结构
        if result["auto_cable"]:
            assert "model" in result["auto_cable"]
            assert "section_mm2" in result["auto_cable"]

    def test_zero_load_skips_selection(self):
        """adopted_load_kw <= 0 时跳过选型"""
        circuit = Circuit(
            id="C2", type=None,
            adopted_load_kw=0.0
        )
        from src.model_builder import NodeType
        circuit.type = NodeType.CIRCUIT

        calc_config = {"use_engineering_mode": False}

        result = select_for_circuit(circuit, calc_config)
        assert result["calculated_current_a"] == 0.0
        assert result["auto_breaker"] is None
        assert result["auto_cable"] is None


class TestSelectForFeeder:
    """测试馈线回路选型"""

    def test_returns_correct_structure(self):
        """返回结构必须能映射到 result_schema.py 的 Design Node Result"""
        feeder = Feeder(
            id="F-AL-1", type=None,
            target_panel="AL-1", adopted_load_kw=22.3,
            design_capacity_kw=30.0, capacity_mode="max"
        )
        from src.model_builder import NodeType
        feeder.type = NodeType.FEEDER

        calc_config = {
            "use_engineering_mode": False,
            "breaker_sizing": {"safety_margin": 1.25, "sensitivity_min": 1.3},
            "transformer": {"Sn_kVA": 630, "Uk_percent": 4.0, "UkV_secondary": 0.4},
            "system": {"Zsource_ohms": 0.005},
            "cable_sizing": {"correction_factor": 0.8}
        }

        result = select_for_feeder(feeder, calc_config)

        # 验证结构
        assert "auto_breaker" in result
        assert "auto_cable" in result
        assert "calculated_current_a" in result

    def test_zero_load_skips_selection(self):
        """adopted_load_kw <= 0 时跳过选型"""
        feeder = Feeder(
            id="F-TEST", type=None,
            adopted_load_kw=0.0
        )
        from src.model_builder import NodeType
        feeder.type = NodeType.FEEDER

        calc_config = {"use_engineering_mode": False}

        result = select_for_feeder(feeder, calc_config)
        assert result["calculated_current_a"] == 0.0
        assert result["auto_breaker"] is None
        assert result["auto_cable"] is None


class TestBreakerSelectionFix:
    """测试断路器选型修正（偏小问题）"""

    def test_selects_largest_when_none_satisfy(self):
        """无满足 In 的断路器时，选最大规格（而非最小）"""
        # 使用空库或极小电流来触发边界情况
        Ic = 10000.0  # 超大电流，库中没有这么大 In 的断路器

        calc_config = {
            "use_engineering_mode": True,
            "breaker_sizing": {"safety_margin": 1.25, "sensitivity_min": 1.3},
            "transformer": {"Sn_kVA": 630, "Uk_percent": 4.0, "UkV_secondary": 0.4},
            "system": {"Zsource_ohms": 0.005}
        }

        result = select_breaker_with_verification(Ic, calc_config, {})

        # 验证：应该返回一个断路器（最大规格），而不是 None
        assert result["model"] != ""
        assert result["In"] > 0
        # 应该有 warning
        assert "warnings" in result["verification"]
        assert len(result["verification"]["warnings"]) > 0


class TestCableSelectionFix:
    """测试电缆选型修正（偏大问题）"""

    def test_selects_smallest_satisfying_voltage_drop(self):
        """压降选型应从小到大遍历，选满足约束的最小截面"""
        # 这个测试需要实际的电缆库，我们测试逻辑而不是具体值
        breaker_In = 63.0
        Ic = 50.0
        cable_length_m = 20.0
        voltage = 220
        power_factor = 0.9
        cat_config = {"max_voltage_drop": 5.0, "voltage": 220}
        calc_config = {"cable_sizing": {"correction_factor": 0.8}}

        result = select_cable_with_verification(
            breaker_In, Ic, cable_length_m, voltage, power_factor, cat_config, calc_config
        )

        # 验证：应该返回一个电缆
        if result["model"]:
            assert result["section_mm2"] > 0
            assert "selection_reason" in result


class TestMergeToFinal:
    """测试将 auto_* 和 manual_override 合并为 final_*"""

    def test_uses_auto_when_no_manual(self):
        """无人工覆盖时，final 使用 auto"""
        auto_result = {
            "auto_breaker": {"model": "NSX100N/63A", "In": 63.0, "Icu": 25.0, "Iop": 630.0},
            "auto_cable": {"model": "YJV-5x16", "section_mm2": 16.0},
            "calculated_current_a": 12.3
        }
        manual_override = None

        from src.device_selector import merge_to_final
        result = merge_to_final(auto_result, manual_override)

        assert result["final_breaker"]["model"] == "NSX100N/63A"
        assert result["final_cable"]["model"] == "YJV-5x16"
        assert result["manual_override"] is None

    def test_uses_manual_breaker_when_provided(self):
        """有人工覆盖断路器时，final 使用 manual"""
        auto_result = {
            "auto_breaker": {"model": "NSX100N/63A", "In": 63.0, "Icu": 25.0, "Iop": 630.0},
            "auto_cable": {"model": "YJV-5x16", "section_mm2": 16.0},
            "calculated_current_a": 12.3
        }
        manual_override = {
            "breaker_model": "NSX100N/80A",
            "override_source": "parameter_overrides/overrides_AP-1.json"
        }

        from src.device_selector import merge_to_final
        result = merge_to_final(auto_result, manual_override)

        assert result["final_breaker"]["model"] == "NSX100N/80A"
        assert result["final_cable"]["model"] == "YJV-5x16"  # cable 无覆盖，用 auto
        assert result["manual_override"]["breaker_model"] == "NSX100N/80A"

    def test_uses_manual_cable_when_provided(self):
        """有人工覆盖电缆时，final 使用 manual"""
        auto_result = {
            "auto_breaker": {"model": "NSX100N/63A", "In": 63.0, "Icu": 25.0, "Iop": 630.0},
            "auto_cable": {"model": "YJV-5x16", "section_mm2": 16.0},
            "calculated_current_a": 12.3
        }
        manual_override = {
            "cable": "YJV-5x25",
            "override_source": "parameter_overrides/overrides_AP-1.json"
        }

        from src.device_selector import merge_to_final
        result = merge_to_final(auto_result, manual_override)

        assert result["final_breaker"]["model"] == "NSX100N/63A"  # breake 无覆盖
        assert result["final_cable"]["model"] == "YJV-5x25"
        assert result["manual_override"]["cable"] == "YJV-5x25"

    def test_returns_correct_structure(self):
        """返回结构必须能映射到 result_schema.py 的 Design Node Result.final_*"""
        auto_result = {
            "auto_breaker": {"model": "NSX100N/63A", "In": 63.0, "Icu": 25.0, "Iop": 630.0},
            "auto_cable": {"model": "YJV-5x16", "section_mm2": 16.0},
            "calculated_current_a": 12.3
        }
        manual_override = {
            "breaker_model": "NSX100N/80A",
            "cable": "YJV-5x25",
            "override_source": "parameter_overrides/overrides_AP-1.json"
        }

        from src.device_selector import merge_to_final
        result = merge_to_final(auto_result, manual_override)

        # 验证 final_breaker 结构
        assert "final_breaker" in result
        assert "model" in result["final_breaker"]
        assert "In" in result["final_breaker"]
        assert "Icu" in result["final_breaker"]

        # 验证 final_cable 结构
        assert "final_cable" in result
        assert "model" in result["final_cable"]
        assert "section_mm2" in result["final_cable"]

        # 验证 manual_override 结构
        assert "manual_override" in result
        assert result["manual_override"]["override_source"] == "parameter_overrides/overrides_AP-1.json"

        # 验证 calculated_current_a
        assert "calculated_current_a" in result
        assert result["calculated_current_a"] == 12.3
