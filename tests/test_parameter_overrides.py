"""
测试参数覆盖 — 验证 manual_override 写入 + 容量字段拦截
"""
import logging
import pytest

from src.model_builder import Panel, Circuit, Feeder, NodeType, find_node_by_id
from src.parameter_overrides import apply_parameter_overrides, _CAPACITY_FIELDS


def _make_panel_with_children():
    """构建带回路的 Panel"""
    panel = Panel(id="P1", type=NodeType.PANEL)
    c1 = Circuit(id="C1", type=NodeType.CIRCUIT, load=5.0,
                 category="lighting", demand_factor=0.8, power_factor=0.9)
    c2 = Circuit(id="C2", type=NodeType.CIRCUIT, load=8.0,
                 category="socket", demand_factor=0.6, power_factor=0.85)
    panel.children = [c1, c2]
    return panel


class TestManualOverrideWritten:
    """覆盖写入 manual_override，不直接改 breaker_model/cable"""

    def test_override_breaker_writes_manual_override(self):
        panel = _make_panel_with_children()
        overrides = {"overrides": {"C2": {"breaker_model": "C20"}}, "source": "parameter_overrides/overrides_P1.json"}
        apply_parameter_overrides(panel, overrides)
        c2 = find_node_by_id(panel, "C2")
        assert c2.manual_override["breaker_model"] == "C20"
        assert c2.manual_override["override_source"] == "parameter_overrides/overrides_P1.json"
        # 不应直接修改原字段
        assert c2.breaker_model == ""

    def test_override_cable_writes_manual_override(self):
        panel = _make_panel_with_children()
        overrides = {"overrides": {"C2": {"cable": "BV-3×4"}}}
        apply_parameter_overrides(panel, overrides)
        c2 = find_node_by_id(panel, "C2")
        assert c2.manual_override["cable"] == "BV-3×4"
        assert c2.cable == ""

    def test_override_multiple_fields(self):
        panel = _make_panel_with_children()
        overrides = {
            "overrides": {
                "C1": {
                    "breaker_model": "C16",
                    "cable": "BV-3×6",
                }
            }
        }
        apply_parameter_overrides(panel, overrides)
        c1 = find_node_by_id(panel, "C1")
        assert c1.manual_override["breaker_model"] == "C16"
        assert c1.manual_override["cable"] == "BV-3×6"
        assert c1.manual_override["override_source"] == "manual"


class TestIncomerOverride:
    """进线覆盖写入 manual_incomer_override"""

    def test_incomer_override_writes_manual_incomer_override(self):
        panel = _make_panel_with_children()
        overrides = {
            "overrides": {
                "incomer": {"breaker_model": "NSX100N/80A", "cable": "YJV-5×16"}
            }
        }
        apply_parameter_overrides(panel, overrides)
        assert panel.manual_incomer_override["breaker_model"] == "NSX100N/80A"
        assert panel.manual_incomer_override["cable"] == "YJV-5×16"
        assert panel.incomer_override["breaker_model"] == "NSX100N/80A"  # 兼容

    def test_incomer_override_source(self):
        panel = Panel(id="ROOT", type=NodeType.PANEL)
        overrides = {
            "overrides": {"incomer": {"breaker_model": "CUSTOM"}},
            "source": "overrides_ROOT.json"
        }
        apply_parameter_overrides(panel, overrides)
        assert panel.manual_incomer_override["override_source"] == "overrides_ROOT.json"


class TestCapacityFieldBlocking:
    """容量类字段禁止进入 overrides"""

    def test_blocks_design_load_kw(self, caplog):
        panel = _make_panel_with_children()
        overrides = {"overrides": {"C1": {"design_load_kw": 99}}}
        with caplog.at_level(logging.WARNING, logger="src.parameter_overrides"):
            apply_parameter_overrides(panel, overrides)
        assert any("design_load_kw" in msg for msg in caplog.messages)
        c1 = find_node_by_id(panel, "C1")
        assert "design_load_kw" not in c1.manual_override

    def test_blocks_adopted_load_kw(self, caplog):
        panel = _make_panel_with_children()
        overrides = {"overrides": {"C1": {"adopted_load_kw": 99}}}
        with caplog.at_level(logging.WARNING, logger="src.parameter_overrides"):
            apply_parameter_overrides(panel, overrides)
        assert any("adopted_load_kw" in msg for msg in caplog.messages)

    def test_blocks_all_capacity_fields(self, caplog):
        panel = _make_panel_with_children()
        for field in _CAPACITY_FIELDS:
            overrides = {"overrides": {"C1": {field: 0}}}
            with caplog.at_level(logging.WARNING, logger="src.parameter_overrides"):
                apply_parameter_overrides(panel, overrides)
            assert any(field in msg for msg in caplog.messages), f"未拦截 {field}"


class TestMissingNodeOverrides:
    def test_missing_node_is_skipped(self, caplog):
        panel = _make_panel_with_children()
        overrides = {"overrides": {"NONEXISTENT": {"breaker_model": "C10"}}}
        with caplog.at_level(logging.WARNING, logger="src.parameter_overrides"):
            apply_parameter_overrides(panel, overrides)
        assert any("NONEXISTENT" in msg for msg in caplog.messages)


class TestEmptyOverrides:
    def test_empty_overrides(self):
        panel = _make_panel_with_children()
        apply_parameter_overrides(panel, {"overrides": {}})
        c1 = find_node_by_id(panel, "C1")
        assert c1.manual_override == {}

    def test_no_device_fields_in_overrides(self):
        panel = _make_panel_with_children()
        overrides = {"overrides": {"C1": {"demand_factor": 0.5}}}  # demand_factor 是容量类
        apply_parameter_overrides(panel, overrides)
        c1 = find_node_by_id(panel, "C1")
        assert c1.manual_override == {}
