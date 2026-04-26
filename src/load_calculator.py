"""
负荷计算与工程选型
实现断路器三步校验法和电缆双重约束法
"""
from .model_builder import Node, Panel, Circuit, Reference, NodeType
from typing import Dict, Any, Optional
import logging
import re
import os
import json

from . import library_loader as lib_loader
from .library_loader import select_breaker_with_verification, select_cable_with_verification, _parse_section

logger = logging.getLogger(__name__)


def calculate_loads(root: Node, calc_config: dict, overrides: dict) -> None:
    for child in root.children:
        calculate_loads(child, calc_config, overrides)

    if isinstance(root, Circuit):
        _calculate_circuit(root, calc_config)
    elif isinstance(root, Panel):
        _calculate_panel(root, calc_config, overrides)


def _calculate_circuit(circuit: Circuit, calc_config: dict) -> None:
    categories = calc_config.get("categories", {})
    cat_config = categories.get(circuit.category, {})

    if circuit.demand_factor == 0.0:
        circuit.demand_factor = cat_config.get("demand_factor_default", 0.8)
    if circuit.power_factor == 0.0:
        circuit.power_factor = cat_config.get("power_factor_default", 0.9)

    voltage = cat_config.get("voltage", 220)

    if voltage >= 380:
        circuit.breaker_current = (circuit.load * circuit.demand_factor * 1000) / (
            1.732 * voltage * circuit.power_factor
        )
    else:
        circuit.breaker_current = (circuit.load * circuit.demand_factor * 1000) / (
            voltage * circuit.power_factor
        )

    use_engineering_mode = calc_config.get("use_engineering_mode", True)

    if not circuit.breaker_model:
        if use_engineering_mode:
            breaker = select_breaker_with_verification(circuit.breaker_current, calc_config, cat_config)
            circuit.breaker_model = breaker["model"]
            circuit.breaker_In = breaker["In"]
            circuit.breaker_Icu = breaker["Icu"]
            circuit.breaker_Iop = breaker["Iop"]
            circuit.verification_result["breaker"] = breaker["verification"]
        else:
            circuit.breaker_model = auto_select_breaker(circuit.breaker_current, calc_config)
            rating = extract_breaker_rating(circuit.breaker_model)
            circuit.breaker_In = rating if rating else 0.0
            circuit.breaker_Icu = 6.0
            circuit.breaker_Iop = 0.0
    else:
        breaker_info = get_breaker_from_library(circuit.breaker_model)
        if breaker_info:
            circuit.breaker_In = breaker_info["In"]
            circuit.breaker_Icu = breaker_info["Icu"]
            circuit.breaker_Iop = breaker_info["Iop"]

    if not circuit.cable:
        if use_engineering_mode:
            cable = select_cable_with_verification(
                circuit.breaker_In,
                circuit.breaker_current,
                circuit.cable_length_m,
                voltage,
                circuit.power_factor,
                cat_config,
                calc_config
            )
            circuit.cable = cable["model"]
            circuit.cable_selection_reason = cable["reason"]
            circuit.verification_result["cable"] = cable["verification"]
        else:
            circuit.cable = auto_select_cable_fallback(circuit.breaker_current, calc_config)


def _calculate_panel(panel: Panel, calc_config: dict, overrides: dict) -> None:
    total = 0.0

    for child in panel.children:
        if isinstance(child, Circuit):
            total += child.load * child.demand_factor
        elif isinstance(child, Reference):
            total += child.aggregated_load

    panel.total_load = total

    voltage = 380
    power_factor = 0.9
    incomer_current = (total * 1000) / (1.732 * voltage * power_factor)

    incomer_override = panel.incomer_override or overrides.get("overrides", {}).get("incomer", {})

    use_engineering_mode = calc_config.get("use_engineering_mode", True)

    if incomer_override and "breaker_model" in incomer_override:
        panel.calculated["incomer_breaker"] = incomer_override["breaker_model"]
    else:
        if use_engineering_mode:
            breaker = select_breaker_with_verification(incomer_current, calc_config, {})
            panel.calculated["incomer_breaker"] = breaker["model"]
        else:
            panel.calculated["incomer_breaker"] = auto_select_breaker(incomer_current, calc_config)

    if incomer_override and "cable" in incomer_override:
        panel.calculated["incomer_cable"] = incomer_override["cable"]
    else:
        if use_engineering_mode:
            breaker_rating = extract_breaker_rating(panel.calculated["incomer_breaker"])
            if breaker_rating:
                cable = select_cable_with_verification(
                    breaker_rating, incomer_current, 20.0, voltage, power_factor, {}, calc_config
                )
                panel.calculated["incomer_cable"] = cable["model"]
            else:
                panel.calculated["incomer_cable"] = auto_select_cable_fallback(incomer_current, calc_config)
        else:
            panel.calculated["incomer_cable"] = auto_select_cable_fallback(incomer_current, calc_config)

    panel.calculated["total_load_kw"] = round(total, 2)
    panel.calculated["incomer_current_a"] = round(incomer_current, 2)


def select_breaker_with_verification(Ic: float, calc_config: dict, cat_config: dict) -> dict:
    """委托给 library_loader 中的实现"""
    return lib_loader.select_breaker_with_verification(Ic, calc_config, cat_config)


def calculate_short_circuit_current(calc_config: dict) -> float:
    tx = calc_config.get("transformer", {})
    Sn = tx.get("Sn_kVA", 630)
    Uk = tx.get("Uk_percent", 4.0) / 100.0
    U2n = tx.get("UkV_secondary", 0.4) * 1000.0

    if U2n == 0 or Sn == 0:
        return 25.0

    Ztx = (Uk * U2n**2) / (100 * Sn)
    Zsource = calc_config.get("system", {}).get("Zsource_ohms", 0.005)
    Ztotal = Ztx + Zsource

    if Ztotal == 0:
        return 25.0

    Ik = U2n / (1.732 * Ztotal)
    return Ik / 1000.0


def calculate_min_short_circuit_current(calc_config: dict) -> float:
    Ik = calculate_short_circuit_current(calc_config)
    return Ik * 0.5


def get_breaker_from_library(model: str) -> Optional[dict]:
    """根据型号获取断路器，使用 library_loader"""
    result = lib_loader.get_breaker_by_model(model)
    if result:
        result = result.copy()
        if "model" not in result:
            result["model"] = model
    return result


def select_cable_with_verification(
    breaker_In: float, Ic: float, cable_length_m: float, voltage: float,
    power_factor: float, cat_config: dict, calc_config: dict
) -> dict:
    """委托给 library_loader 中的实现"""
    return lib_loader.select_cable_with_verification(
        breaker_In, Ic, cable_length_m, voltage, power_factor, cat_config, calc_config
    )


def extract_breaker_rating(breaker_model: str) -> Optional[float]:
    if not breaker_model:
        return None

    match = re.search(r'C(\d+(?:\.\d+)?)', breaker_model, re.IGNORECASE)
    if match:
        return float(match.group(1))

    match = re.search(r'/(\d+(?:\.\d+)?)A', breaker_model, re.IGNORECASE)
    if match:
        return float(match.group(1))

    match = re.search(r'(\d+(?:\.\d+)?)A?$', breaker_model, re.IGNORECASE)
    if match:
        return float(match.group(1))

    return None


def auto_select_cable_fallback(current_a: float, config: dict) -> str:
    """自动选择电缆，使用 library_loader"""
    cables = lib_loader.load_cables()
    if not cables:
        return "YJV-5×25"

    cable_type = config.get("cable_sizing", {}).get("default_type", "BV")
    correction_factor = config.get("cable_sizing", {}).get("correction_factor", 0.8)

    all_cables = []
    categories = cables.get("categories", {})
    for cat in categories.values():
        for series in cat.values():
            for model, cbl in series.items():
                entry = cbl.copy()
                entry["model"] = model
                all_cables.append(entry)

    all_cables_sorted = sorted(all_cables, key=lambda x: _parse_section(x.get("section", 0)))

    for cbl in all_cables_sorted:
        Iz = cbl.get("ampacity", 0) * correction_factor
        if Iz >= current_a:
            return cbl.get("model", f"{cable_type}-{cbl.get('section', '')}")

    if all_cables_sorted:
        return all_cables_sorted[-1].get("model", "YJV-5×25")
    return "YJV-5×25"


def auto_select_cable(current_a: float, config: dict) -> str:
    return auto_select_cable_fallback(current_a, config)


def auto_select_breaker(current_a: float, config: dict) -> str:
    """自动选择断路器，使用 library_loader"""
    result = lib_loader.select_breaker_for_current(current_a)
    if result:
        return result.get("model", f"C{int(current_a) + 10}")
    return f"C{int(current_a) + 10}"
