"""
设备选型器 - 阶段3自动选型。

读取 node.adopted_load_kw / breaker_current / _constraint，
生成 auto_breaker / auto_cable。

修正问题：
1. 断路器选型偏小：无满足 In 时不再选最小规格，选最大规格并标记 warning
2. 电缆压降选型偏大：改从小到大遍历，选满足约束的最小截面

输出结构必须映射到 result_schema.py 的 Design Node Result：
  - auto_breaker: {model, In, Icu, Iop, selection_reason}
  - auto_cable: {model, section_mm2, selection_reason}
"""

from typing import Dict, Any, Optional
import logging

from . import library_loader

logger = logging.getLogger(__name__)


def select_for_circuit(circuit, calc_config: Dict[str, Any]) -> Dict[str, Any]:
    """
    为末端回路选择设备。
    输入：circuit（含 adopted_load_kw, phase, category, cable_length_m）
    输出：映射到 result_schema.Design Node Result.auto_*
    """
    result = {
        "auto_breaker": None,
        "auto_cable": None,
        "calculated_current_a": 0.0,
    }

    # 1. 计算计算电流 Ic
    categories = calc_config.get("categories", {})
    cat_config = categories.get(circuit.category, {})
    voltage = cat_config.get("voltage", 220)

    if circuit.adopted_load_kw <= 0:
        logger.warning(f"Circuit {circuit.id}: adopted_load_kw={circuit.adopted_load_kw} <= 0，跳过选型")
        return result

    if voltage >= 380:
        Ic = (circuit.adopted_load_kw * 1000) / (1.732 * voltage * circuit.power_factor)
    else:
        Ic = (circuit.adopted_load_kw * 1000) / (voltage * circuit.power_factor)

    result["calculated_current_a"] = round(Ic, 2)

    # 2. 断路器选型
    use_engineering_mode = calc_config.get("use_engineering_mode", True)
    if use_engineering_mode:
        breaker = select_breaker_with_verification(Ic, calc_config, cat_config)
    else:
        breaker = select_breaker_simple(Ic, calc_config)

    result["auto_breaker"] = breaker

    # 3. 电缆选型
    if breaker and breaker.get("In", 0) > 0:
        if use_engineering_mode:
            cable = select_cable_with_verification(
                breaker["In"], Ic, circuit.cable_length_m,
                voltage, circuit.power_factor, cat_config, calc_config
            )
        else:
            cable = select_cable_simple(breaker["In"], calc_config)
        result["auto_cable"] = cable

    return result


def select_for_feeder(feeder, calc_config: Dict[str, Any]) -> Dict[str, Any]:
    """
    为馈线回路选择设备。
    输入：feeder（含 adopted_load_kw, target_panel）
    输出：映射到 result_schema.Design Node Result.auto_*
    """
    result = {
        "auto_breaker": None,
        "auto_cable": None,
        "calculated_current_a": 0.0,
    }

    if feeder.adopted_load_kw <= 0:
        logger.warning(f"Feeder {feeder.id}: adopted_load_kw={feeder.adopted_load_kw} <= 0，跳过选型")
        return result

    # 馈线按 380V 三相计算
    voltage = 380
    power_factor = 0.9
    Ic = (feeder.adopted_load_kw * 1000) / (1.732 * voltage * power_factor)
    result["calculated_current_a"] = round(Ic, 2)

    # 断路器选型
    use_engineering_mode = calc_config.get("use_engineering_mode", True)
    if use_engineering_mode:
        breaker = select_breaker_with_verification(Ic, calc_config, {})
    else:
        breaker = select_breaker_simple(Ic, calc_config)

    result["auto_breaker"] = breaker

    # 电缆选型
    if breaker and breaker.get("In", 0) > 0:
        if use_engineering_mode:
            cable = select_cable_with_verification(
                breaker["In"], Ic, feeder.cable_length_m,
                voltage, power_factor, {}, calc_config
            )
        else:
            cable = select_cable_simple(breaker["In"], calc_config)
        result["auto_cable"] = cable

    return result


def select_breaker_with_verification(Ic: float, calc_config: dict, cat_config: dict) -> Dict[str, Any]:
    """
    三步校验法选择断路器（修正版）。
    问题修正：无满足 In 的断路器时，选最大规格（而非最小），并标记 warning。
    """
    breakers = library_loader.load_breakers()
    if not breakers:
        return _fallback_breaker()

    safety_margin = calc_config.get("breaker_sizing", {}).get("safety_margin", 1.25)
    sensitivity_min = calc_config.get("breaker_sizing", {}).get("sensitivity_min", 1.3)

    Ik = library_loader._calculate_short_circuit_current(calc_config)
    Ik_min = Ik * 0.5

    verification = {
        "step1_In": {"passed": False, "required": round(Ic * safety_margin, 2), "selected": 0.0},
        "step2_Icu": {"passed": False, "required": round(Ik, 2), "selected": 0.0},
        "step3_sensitivity": {"passed": False, "required": round(sensitivity_min, 2), "selected": 0.0},
        "warnings": []
    }

    required_In = Ic * safety_margin

    # 展平所有断路器，按 In 排序（从小到大）
    all_breakers = []
    categories = breakers.get("categories", {})
    for cat in categories.values():
        for series in cat.values():
            for model, brk in series.items():
                entry = brk.copy()
                entry["model"] = model
                all_breakers.append(entry)

    all_breakers.sort(key=lambda x: x.get("In", 0))

    # Step1: 筛选 In >= required_In（选最小满足者）
    candidates = [b for b in all_breakers if b.get("In", 0) >= required_In]

    if not candidates:
        # 修正：无满足者时选最大规格，而非最小
        candidates = [all_breakers[-1]] if all_breakers else []
        verification["warnings"].append(
            f"无满足 In>={required_In}A 的断路器，使用最大规格"
        )

    selected = None
    for brk in candidates:
        verification["step1_In"]["selected"] = brk.get("In", 0.0)
        verification["step1_In"]["passed"] = True

        # Step2: Icu >= Ik
        verification["step2_Icu"]["required"] = round(Ik, 2)
        verification["step2_Icu"]["selected"] = brk.get("Icu", 0.0)
        verification["step2_Icu"]["passed"] = brk.get("Icu", 0.0) >= Ik

        if brk.get("Icu", 0.0) < Ik:
            continue

        # Step3: 灵敏度校验
        Iop = brk.get("Iop", 0.0)
        sensitivity = Ik_min / Iop if Iop > 0 else 0
        verification["step3_sensitivity"]["required"] = sensitivity_min
        verification["step3_sensitivity"]["selected"] = round(sensitivity, 2)
        verification["step3_sensitivity"]["passed"] = sensitivity >= sensitivity_min

        selected = brk
        break

    if not selected:
        selected = candidates[-1] if candidates else _fallback_breaker()
        verification["warnings"].append("三步校验未完全通过，使用可用断路器")

    reason = (f"按 Ic={round(Ic, 2)}A, 安全系数={safety_margin}, "
             f"选 In={selected.get('In', 0)}A, Icu={selected.get('Icu', 0)}kA")

    return {
        "model": selected.get("model", ""),
        "In": selected.get("In", 0.0),
        "Icu": selected.get("Icu", 0.0),
        "Iop": selected.get("Iop", 0.0),
        "selection_reason": reason,
        "verification": verification,
    }


def select_cable_with_verification(
    breaker_In: float, Ic: float, cable_length_m: float,
    voltage: float, power_factor: float,
    cat_config: dict, calc_config: dict
) -> Dict[str, Any]:
    """
    双重约束法选择电缆（修正版）。
    问题修正：压降选型改从小到大遍历，选满足约束的最小截面。
    """
    cables = library_loader.load_cables()
    if not cables:
        return _fallback_cable()

    max_voltage_drop = cat_config.get("max_voltage_drop", 5.0) if cat_config else 5.0
    correction_factor = calc_config.get("cable_sizing", {}).get("correction_factor", 0.8)

    verification = {
        "constraint1_ampacity": {"passed": False, "cable": "", "Iz_corrected": 0.0},
        "constraint2_voltage": {"passed": False, "cable": "", "voltage_drop_percent": 0.0},
        "final_cable": "",
        "reason": ""
    }

    # 展平电缆，按截面排序（从小到大）
    all_cables = []
    categories = cables.get("categories", {})
    for cat in categories.values():
        for series in cat.values():
            for model, cbl in series.items():
                entry = cbl.copy()
                entry["model"] = model
                all_cables.append(entry)

    all_cables_sorted = sorted(all_cables, key=lambda x: _parse_section(x.get("section", 0)))

    # 约束1：载流量 >= In（选最小满足者）
    selected_by_ampacity = None
    for cbl in all_cables_sorted:
        Iz = cbl.get("ampacity", 0) * correction_factor
        if Iz >= breaker_In:
            selected_by_ampacity = cbl
            verification["constraint1_ampacity"]["passed"] = True
            verification["constraint1_ampacity"]["cable"] = cbl.get("model", "")
            verification["constraint1_ampacity"]["Iz_corrected"] = round(Iz, 2)
            break

    if not selected_by_ampacity and all_cables_sorted:
        # 修正：无满足者时选最大截面
        selected_by_ampacity = all_cables_sorted[-1]
        verification["constraint1_ampacity"]["cable"] = selected_by_ampacity.get("model", "")
        verification["warnings"] = ["无满足载流量要求的电缆，使用最大截面"]

    # 约束2：压降 <= 限值（从小到大选第一个满足的）
    selected_by_voltage = None
    for cbl in all_cables_sorted:  # 从小到大遍历
        vdrop = _calculate_voltage_drop(
            Ic, cbl.get("section", 0), cable_length_m, voltage, power_factor, cbl
        )
        if vdrop <= max_voltage_drop:
            selected_by_voltage = cbl
            verification["constraint2_voltage"]["passed"] = True
            verification["constraint2_voltage"]["cable"] = cbl.get("model", "")
            verification["constraint2_voltage"]["voltage_drop_percent"] = round(vdrop, 2)
            break

    if not selected_by_voltage and all_cables_sorted:
        selected_by_voltage = all_cables_sorted[-1]  # 选最大截面
        verification["warnings"] = verification.get("warnings", [])
        verification["warnings"].append("无满足压降要求的电缆，使用最大截面")

    # 选较大者（载流量和压降约束的较大截面）
    final_cable = selected_by_ampacity
    if selected_by_ampacity and selected_by_voltage:
        if _parse_section(selected_by_voltage.get("section", 0)) > _parse_section(selected_by_ampacity.get("section", 0)):
            final_cable = selected_by_voltage
    elif selected_by_voltage:
        final_cable = selected_by_voltage

    if not final_cable:
        return _fallback_cable()

    verification["final_cable"] = final_cable.get("model", "")
    reason = (f"载流量选 {selected_by_ampacity.get('model', '') if selected_by_ampacity else '无'}, "
             f"压降选 {selected_by_voltage.get('model', '') if selected_by_voltage else '无'}, "
             f"最终选 {final_cable.get('model', '')}")

    return {
        "model": final_cable.get("model", ""),
        "section_mm2": _parse_section(final_cable.get("section", 0)),
        "selection_reason": reason,
        "verification": verification,
    }


def select_breaker_simple(Ic: float, calc_config: dict) -> Dict[str, Any]:
    """简单模式断路器选型（修正版）"""
    breakers = library_loader.load_breakers()
    if not breakers:
        return _fallback_breaker()

    # 展平，按 In 排序
    all_breakers = []
    categories = breakers.get("categories", {})
    for cat in categories.values():
        for series in cat.values():
            for model, brk in series.items():
                entry = brk.copy()
                entry["model"] = model
                all_breakers.append(entry)

    all_breakers.sort(key=lambda x: x.get("In", 0))

    # 选最小满足 In >= Ic 的
    for brk in all_breakers:
        if brk.get("In", 0) >= Ic:
            return {
                "model": brk.get("model", ""),
                "In": brk.get("In", 0.0),
                "Icu": brk.get("Icu", 0.0),
                "Iop": brk.get("Iop", 0.0),
                "selection_reason": f"简单模式：In={brk.get('In', 0)}A >= Ic={round(Ic, 2)}A",
                "verification": {}
            }

    # 修正：无满足者选最大规格
    if all_breakers:
        brk = all_breakers[-1]
        return {
            "model": brk.get("model", ""),
            "In": brk.get("In", 0.0),
            "Icu": brk.get("Icu", 0.0),
            "Iop": brk.get("Iop", 0.0),
            "selection_reason": f"警告：无满足 Ic={round(Ic, 2)}A 的断路器，使用最大规格",
            "verification": {"warnings": ["使用最大规格"]}
        }

    return _fallback_breaker()


def select_cable_simple(breaker_In: float, calc_config: dict) -> Dict[str, Any]:
    """简单模式电缆选型（修正版）"""
    cables = library_loader.load_cables()
    if not cables:
        return _fallback_cable()

    correction_factor = calc_config.get("cable_sizing", {}).get("correction_factor", 0.8)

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
        if Iz >= breaker_In:
            return {
                "model": cbl.get("model", ""),
                "section_mm2": _parse_section(cbl.get("section", 0)),
                "selection_reason": f"简单模式：Iz={round(Iz, 2)}A >= In={breaker_In}A",
                "verification": {}
            }

    # 修正：无满足者选最大截面
    if all_cables_sorted:
        cbl = all_cables_sorted[-1]
        return {
            "model": cbl.get("model", ""),
            "section_mm2": _parse_section(cbl.get("section", 0)),
            "selection_reason": f"警告：无满足载流量的电缆，使用最大截面",
            "verification": {"warnings": ["使用最大截面"]}
        }

    return _fallback_cable()


def _calculate_voltage_drop(
    Ic: float, section, length_m: float, voltage: float,
    power_factor: float, cable_data: dict
) -> float:
    """计算电压降百分比"""
    r_20 = cable_data.get("r_20", 0.0)
    x = cable_data.get("x", 0.08)

    temp_coeff = 0.00393
    r_70 = r_20 * (1 + temp_coeff * (70 - 20))

    length_km = length_m / 1000.0

    delta_U = 1.732 * Ic * length_km * (r_70 * power_factor + x * (1 - power_factor ** 2) ** 0.5)
    return (delta_U / voltage) * 100


def _parse_section(section) -> float:
    """解析截面为数值"""
    if isinstance(section, (int, float)):
        return float(section)
    if isinstance(section, str):
        import re
        match = re.search(r'(\d+(\.\d+)?)', section)
        if match:
            return float(match.group(1))
    return 0.0


def _fallback_breaker() -> dict:
    """返回默认断路器"""
    return {
        "model": "NSX100N/100A",
        "In": 100.0,
        "Icu": 36.0,
        "Iop": 800.0,
        "selection_reason": "使用默认断路器",
        "verification": {"warnings": ["使用默认断路器"]}
    }


def _fallback_cable() -> dict:
    """返回默认电缆"""
    return {
        "model": "YJV-5×25",
        "section_mm2": 25.0,
        "selection_reason": "使用默认电缆",
        "verification": {"warnings": ["使用默认电缆"]}
    }


def merge_to_final(auto_result: Dict[str, Any], manual_override: Dict[str, Any]) -> Dict[str, Any]:
    """
    将 auto_* 和 manual_override 合并为 final_*。
    映射到 result_schema.py 的 Design Node Result.final_*

    逻辑：final = manual if manual else auto
    """
    result = {}

    # 合并断路器
    auto_breaker = auto_result.get("auto_breaker") or {}
    manual_breaker = (manual_override or {}).get("breaker_model")
    manual_override_data = (manual_override or {}).get("override_source")

    if manual_breaker and auto_breaker:
        # 使用 manual 覆盖，但保留 auto 的 In/Icu/Iop
        final_breaker = auto_breaker.copy()
        final_breaker["model"] = manual_breaker
        # 尝试从库中获取 manual 断路器的参数
        from .library_loader import get_breaker_by_model
        manual_info = get_breaker_by_model(manual_breaker)
        if manual_info:
            final_breaker["In"] = manual_info.get("In", auto_breaker.get("In", 0.0))
            final_breaker["Icu"] = manual_info.get("Icu", auto_breaker.get("Icu", 0.0))
            final_breaker["Iop"] = manual_info.get("Iop", auto_breaker.get("Iop", 0.0))
        result["final_breaker"] = final_breaker
    elif manual_breaker:
        # 只有 manual，没有 auto（异常情况）
        from .library_loader import get_breaker_by_model
        manual_info = get_breaker_by_model(manual_breaker)
        if manual_info:
            result["final_breaker"] = {
                "model": manual_breaker,
                "In": manual_info.get("In", 0.0),
                "Icu": manual_info.get("Icu", 0.0),
                "Iop": manual_info.get("Iop", 0.0),
            }
        else:
            result["final_breaker"] = {"model": manual_breaker, "In": 0.0, "Icu": 0.0, "Iop": 0.0}
    else:
        # 使用 auto
        result["final_breaker"] = auto_breaker or {"model": "", "In": 0.0, "Icu": 0.0, "Iop": 0.0}

    # 合并电缆
    auto_cable = auto_result.get("auto_cable") or {}
    manual_cable = (manual_override or {}).get("cable")

    if manual_cable and auto_cable:
        final_cable = auto_cable.copy()
        final_cable["model"] = manual_cable
        from .library_loader import get_cable_by_model
        manual_info = get_cable_by_model(manual_cable)
        if manual_info:
            final_cable["section_mm2"] = manual_info.get("section", auto_cable.get("section_mm2", 0.0))
        result["final_cable"] = final_cable
    elif manual_cable:
        from .library_loader import get_cable_by_model
        manual_info = get_cable_by_model(manual_cable)
        if manual_info:
            result["final_cable"] = {
                "model": manual_cable,
                "section_mm2": manual_info.get("section", 0.0),
            }
        else:
            result["final_cable"] = {"model": manual_cable, "section_mm2": 0.0}
    else:
        result["final_cable"] = auto_cable or {"model": "", "section_mm2": 0.0}

    # 计算电流
    result["calculated_current_a"] = auto_result.get("calculated_current_a", 0.0)

    # 人工覆盖信息
    if manual_override_data:
        result["manual_override"] = {
            "breaker_model": manual_breaker,
            "cable": manual_cable,
            "override_source": manual_override_data,
        }
    else:
        result["manual_override"] = None

    return result
