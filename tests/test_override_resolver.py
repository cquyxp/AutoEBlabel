"""
测试覆盖解析器 — auto + manual → final 合并逻辑
"""
import pytest
from src.model_builder import Panel, Circuit, Feeder, NodeType
from src.override_resolver import resolve_all, _build_breaker_dict, _build_cable_dict


def _make_circuit(**kwargs) -> Circuit:
    defaults = dict(id="C1", type=NodeType.CIRCUIT, load=5.0, category="lighting")
    defaults.update(kwargs)
    return Circuit(**defaults)


def _make_feeder(**kwargs) -> Feeder:
    defaults = dict(id="F1", type=NodeType.FEEDER, target_panel="P2")
    defaults.update(kwargs)
    return Feeder(**defaults)


def _make_panel(**kwargs) -> Panel:
    defaults = dict(id="P1", type=NodeType.PANEL)
    defaults.update(kwargs)
    return Panel(**defaults)


class TestBuildHelpers:
    def test_build_breaker_dict(self):
        d = _build_breaker_dict("C16", In=16.0, Icu=6.0, Iop=160.0)
        assert d == {"model": "C16", "In": 16.0, "Icu": 6.0, "Iop": 160.0}

    def test_build_cable_dict(self):
        d = _build_cable_dict("YJV-5×16", section_mm2=16.0)
        assert d == {"model": "YJV-5×16", "section_mm2": 16.0}


class TestCircuitResolve:
    def test_no_manual_final_equals_auto(self):
        c = _make_circuit()
        c.auto_breaker = {"model": "C16", "In": 16.0, "Icu": 6.0, "Iop": 160.0}
        c.auto_cable = {"model": "BV-3×6", "section_mm2": 6.0}
        resolve_all(c)
        assert c.final_breaker["model"] == "C16"
        assert c.final_breaker["source"] == "auto"
        assert c.final_cable["model"] == "BV-3×6"
        assert c.final_cable["source"] == "auto"

    def test_manual_overrides_auto_breaker(self):
        c = _make_circuit()
        c.auto_breaker = {"model": "C16", "In": 16.0, "Icu": 6.0, "Iop": 160.0}
        c.manual_override = {"breaker_model": "C20", "override_source": "manual"}
        resolve_all(c)
        assert c.final_breaker["model"] == "C20"
        assert c.final_breaker["source"] == "manual"
        # auto 的 In/Icu/Iop 保留（manual 未提供）
        assert c.final_breaker["In"] == 16.0

    def test_manual_overrides_auto_cable(self):
        c = _make_circuit()
        c.auto_cable = {"model": "BV-3×6", "section_mm2": 6.0}
        c.manual_override = {"cable": "YJV-3×10", "override_source": "manual"}
        resolve_all(c)
        assert c.final_cable["model"] == "YJV-3×10"
        assert c.final_cable["source"] == "manual"

    def test_manual_with_both_overrides(self):
        c = _make_circuit()
        c.auto_breaker = {"model": "C16", "In": 16.0, "Icu": 6.0, "Iop": 160.0}
        c.auto_cable = {"model": "BV-3×6", "section_mm2": 6.0}
        c.manual_override = {
            "breaker_model": "C20",
            "cable": "YJV-3×10",
            "override_source": "parameter_overrides/overrides_P1.json"
        }
        resolve_all(c)
        assert c.final_breaker["model"] == "C20"
        assert c.final_cable["model"] == "YJV-3×10"
        assert c.final_breaker["source"] == "parameter_overrides/overrides_P1.json"

    def test_empty_auto_and_no_manual(self):
        c = _make_circuit()
        resolve_all(c)
        assert c.final_breaker == {}
        assert c.final_cable == {}

    def test_auto_from_existing_fields_fallback(self):
        """auto_* 为空时从 breaker_model/cable 等字段组装"""
        c = _make_circuit(breaker_model="C16", breaker_In=16.0, breaker_Icu=6.0, breaker_Iop=160.0, cable="BV-3×6")
        resolve_all(c)
        assert c.final_breaker["model"] == "C16"
        assert c.final_breaker["In"] == 16.0
        assert c.final_cable["model"] == "BV-3×6"


class TestFeederResolve:
    def test_feeder_resolve(self):
        f = _make_feeder()
        f.auto_breaker = {"model": "NSX100N/63A", "In": 63.0, "Icu": 25.0, "Iop": 630.0}
        f.auto_cable = {"model": "YJV-5×16", "section_mm2": 16.0}
        f.manual_override = {"breaker_model": "NSX100N/80A", "override_source": "manual"}
        resolve_all(f)
        assert f.final_breaker["model"] == "NSX100N/80A"
        assert f.final_breaker["In"] == 63.0  # 保留 auto 的 In
        assert f.final_cable["model"] == "YJV-5×16"  # cable 无覆盖，用 auto


class TestPanelIncomerResolve:
    def test_panel_incomer_no_manual(self):
        p = _make_panel()
        p.calculated = {"incomer_breaker": "MT16H1", "incomer_cable": "YJV-4×95"}
        resolve_all(p)
        assert p.final_incomer_breaker["model"] == "MT16H1"
        assert p.final_incomer_breaker["source"] == "auto"
        assert p.final_incomer_cable["model"] == "YJV-4×95"

    def test_panel_incomer_with_manual(self):
        p = _make_panel()
        p.calculated = {"incomer_breaker": "MT16H1", "incomer_cable": "YJV-4×95"}
        p.manual_incomer_override = {"breaker_model": "MT25H1", "override_source": "manual"}
        resolve_all(p)
        assert p.final_incomer_breaker["model"] == "MT25H1"
        assert p.final_incomer_breaker["source"] == "manual"
        assert p.final_incomer_cable["model"] == "YJV-4×95"  # 无覆盖

    def test_panel_incomer_empty(self):
        p = _make_panel()
        resolve_all(p)
        assert p.final_incomer_breaker == {}
        assert p.final_incomer_cable == {}


class TestResolveAllTree:
    def test_recursive_resolve(self):
        """resolve_all 递归处理整棵树"""
        panel = _make_panel()
        c1 = _make_circuit(id="C1")
        c1.auto_breaker = {"model": "C10"}
        c2 = _make_circuit(id="C2")
        c2.auto_cable = {"model": "BV-3×4"}
        panel.children = [c1, c2]
        resolve_all(panel)
        assert c1.final_breaker["model"] == "C10"
        assert c2.final_cable["model"] == "BV-3×4"
