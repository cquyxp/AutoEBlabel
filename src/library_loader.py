"""
库加载器 - 统一加载设备库
"""
import json
import os
from typing import Dict, Any, List, Optional

_LIBRARY_CACHE: Dict[str, Any] = {}


def _get_library_path() -> str:
    """获取库目录路径"""
    src_dir = os.path.dirname(os.path.abspath(__file__))
    root_dir = os.path.dirname(src_dir)
    return os.path.join(root_dir, "libraries")


def _load_library(name: str) -> Any:
    """加载库文件，带缓存"""
    if name in _LIBRARY_CACHE:
        return _LIBRARY_CACHE[name]

    lib_path = _get_library_path()
    file_path = os.path.join(lib_path, f"{name}.json")

    if not os.path.exists(file_path):
        return None

    try:
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        _LIBRARY_CACHE[name] = data
        return data
    except Exception as e:
        return None


def load_breakers() -> Optional[Dict[str, Any]]:
    """加载断路器库"""
    return _load_library("breakers")


def load_cables() -> Optional[Dict[str, Any]]:
    """加载电缆库"""
    return _load_library("cables")


def load_categories() -> Optional[Dict[str, Any]]:
    """加载回路分类库"""
    return _load_library("categories")


def load_components() -> Optional[Dict[str, Any]]:
    """加载其他元件库"""
    return _load_library("components")


def load_engineering_rules() -> Optional[Dict[str, Any]]:
    """加载工程规则库"""
    return _load_library("engineering_rules")


def get_all_breaker_models() -> List[str]:
    """获取所有断路器型号列表"""
    breakers = load_breakers()
    if not breakers:
        return []

    models = []
    categories = breakers.get("categories", {})
    for cat in categories.values():
        for series in cat.values():
            models.extend(list(series.keys()))
    return models


def get_all_cable_models() -> List[str]:
    """获取所有电缆型号列表"""
    cables = load_cables()
    if not cables:
        return []

    models = []
    categories = cables.get("categories", {})
    for cat in categories.values():
        for series in cat.values():
            models.extend(list(series.keys()))
    return models


def get_breaker_by_model(model: str) -> Optional[Dict[str, Any]]:
    """根据型号获取断路器"""
    breakers = load_breakers()
    if not breakers:
        return None

    categories = breakers.get("categories", {})
    for cat in categories.values():
        for series in cat.values():
            if model in series:
                return series[model]
    return None


def get_cable_by_model(model: str) -> Optional[Dict[str, Any]]:
    """根据型号获取电缆"""
    cables = load_cables()
    if not cables:
        return None

    categories = cables.get("categories", {})
    for cat in categories.values():
        for series in cat.values():
            if model in series:
                return series[model]
    return None


def get_category_by_id(category_id: str) -> Optional[Dict[str, Any]]:
    """根据ID获取回路分类"""
    cats = load_categories()
    if not cats:
        return None

    categories = cats.get("categories", {})
    for group in categories.values():
        for cat in group.values():
            if cat.get("id") == category_id:
                return cat
    return None


def select_breaker_for_current(calc_current: float) -> Optional[Dict[str, Any]]:
    """从库中选择合适的断路器（In > calc_current）"""
    breakers = load_breakers()
    if not breakers:
        return None

    candidate: Optional[Dict[str, Any]] = None
    min_in = float("inf")

    categories = breakers.get("categories", {})
    for cat in categories.values():
        for series in cat.values():
            for brk in series.values():
                in_rating = brk.get("In", 0)
                if in_rating >= calc_current and in_rating < min_in:
                    min_in = in_rating
                    candidate = brk

    return candidate


def select_cable_for_breaker_in(breaker_in: float) -> Optional[Dict[str, Any]]:
    """根据断路器In选择合适的电缆（载流量 > In）"""
    cables = load_cables()
    if not cables:
        return None

    candidate: Optional[Dict[str, Any]] = None
    min_section = float("inf")

    categories = cables.get("categories", {})
    for cat in categories.values():
        for series in cat.values():
            for cbl in series.values():
                ampacity = cbl.get("ampacity", 0)
                section = cbl.get("section", 0)
                if ampacity >= breaker_in and section < min_section:
                    min_section = section
                    candidate = cbl

    return candidate


def select_breaker_with_verification(Ic: float, calc_config: dict, cat_config: dict) -> dict:
    """三步校验法选择断路器：In ≥ Ic×安全系数 → Icu ≥ Ik → 灵敏度校验"""
    breakers = load_breakers()
    if not breakers:
        return _fallback_breaker()

    safety_margin = calc_config.get("breaker_sizing", {}).get("safety_margin", 1.25)
    sensitivity_min = calc_config.get("breaker_sizing", {}).get("sensitivity_min", 1.3)

    verification = {
        "step1_In": {"passed": False, "required": 0.0, "selected": 0.0},
        "step2_Icu": {"passed": False, "required": 0.0, "selected": 0.0},
        "step3_sensitivity": {"passed": False, "required": 0.0, "selected": 0.0},
        "warnings": []
    }

    required_In = Ic * safety_margin
    Ik = _calculate_short_circuit_current(calc_config)
    Ik_min = Ik * 0.5

    # 展平所有断路器
    all_breakers = []
    categories = breakers.get("categories", {})
    for cat in categories.values():
        for series in cat.values():
            for model, brk in series.items():
                entry = brk.copy()
                entry["model"] = model
                all_breakers.append(entry)

    # Step 1: 筛选 In >= required_In
    candidates = [b for b in all_breakers if b.get("In", 0) >= required_In]
    if not candidates:
        candidates = sorted(all_breakers, key=lambda x: x.get("In", 0))
        if candidates:
            verification["warnings"].append("无满足In要求的断路器，使用最小规格")
            candidates = [candidates[0]]
        else:
            return _fallback_breaker()

    candidates.sort(key=lambda x: x.get("In", 0))
    selected = None

    for brk in candidates:
        verification["step1_In"]["required"] = round(required_In, 2)
        verification["step1_In"]["selected"] = brk.get("In", 0)
        verification["step1_In"]["passed"] = True

        verification["step2_Icu"]["required"] = round(Ik, 2)
        verification["step2_Icu"]["selected"] = brk.get("Icu", 0)
        verification["step2_Icu"]["passed"] = brk.get("Icu", 0) >= Ik

        if brk.get("Icu", 0) < Ik:
            continue

        Iop = brk.get("Iop", 0)
        sensitivity = Ik_min / Iop if Iop > 0 else 0
        verification["step3_sensitivity"]["required"] = sensitivity_min
        verification["step3_sensitivity"]["selected"] = round(sensitivity, 2)
        verification["step3_sensitivity"]["passed"] = sensitivity >= sensitivity_min

        selected = brk
        break

    if not selected:
        selected = candidates[-1] if candidates else _fallback_breaker()["model"]
        verification["warnings"].append("三步校验未完全通过，使用可用断路器")

    return {
        "model": selected.get("model", ""),
        "In": selected.get("In", 0),
        "Icu": selected.get("Icu", 0),
        "Iop": selected.get("Iop", 0),
        "verification": verification
    }


def select_cable_with_verification(
    breaker_In: float, Ic: float, cable_length_m: float, voltage: float,
    power_factor: float, cat_config: dict, calc_config: dict
) -> dict:
    """双重约束法选择电缆：载流量 ≥ In → 压降 ≤ 限值"""
    cables = load_cables()
    if not cables:
        return _fallback_cable()

    cable_type = cat_config.get("cable_type", "BV")
    correction_factor = calc_config.get("cable_sizing", {}).get("correction_factor", 0.8)
    max_voltage_drop = cat_config.get("max_voltage_drop", 5.0)

    verification = {
        "constraint1_ampacity": {"passed": False, "cable": "", "Iz_corrected": 0.0},
        "constraint2_voltage": {"passed": False, "cable": "", "voltage_drop_percent": 0.0},
        "final_cable": "", "reason": ""
    }

    # 展平电缆
    all_cables = []
    categories = cables.get("categories", {})
    for cat in categories.values():
        for series in cat.values():
            for model, cbl in series.items():
                entry = cbl.copy()
                entry["model"] = model
                all_cables.append(entry)

    # 按截面排序
    all_cables_sorted = sorted(all_cables, key=lambda x: _parse_section(x.get("section", 0)))

    # 约束1：载流量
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
        selected_by_ampacity = all_cables_sorted[-1]
        verification["constraint1_ampacity"]["cable"] = selected_by_ampacity.get("model", "")

    # 约束2：压降
    selected_by_voltage = None
    for cbl in reversed(all_cables_sorted):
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
        selected_by_voltage = all_cables_sorted[0]
        verification["constraint2_voltage"]["cable"] = selected_by_voltage.get("model", "")

    # 选较大者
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
    verification["reason"] = reason

    return {
        "model": final_cable.get("model", ""),
        "reason": reason,
        "verification": verification
    }


def _calculate_voltage_drop(
    Ic: float, section, length_m: float, voltage: float,
    power_factor: float, cable_data: dict
) -> float:
    """计算电压降百分比，修复单位：r_20/x 单位 Ω/km，length 转为 km"""
    r_20 = cable_data.get("r_20", 0.0)
    x = cable_data.get("x", 0.08)

    temp_coeff = 0.00393
    r_70 = r_20 * (1 + temp_coeff * (70 - 20))

    length_km = length_m / 1000.0  # 修复：Ω/km 需要 km 单位

    delta_U = 1.732 * Ic * length_km * (r_70 * power_factor + x * (1 - power_factor ** 2) ** 0.5)
    return (delta_U / voltage) * 100


def _parse_section(section) -> float:
    """解析截面为数值，支持 '2.5' 或 '3×2.5' 格式"""
    if isinstance(section, (int, float)):
        return float(section)
    if isinstance(section, str):
        import re
        match = re.search(r'(\d+(?:\.\d+)?)', section)
        if match:
            return float(match.group(1))
    return 0.0


def _calculate_short_circuit_current(calc_config: dict) -> float:
    """计算短路电流"""
    tx = calc_config.get("transformer", {})
    Sn = tx.get("Sn_kVA", 630)
    Uk = tx.get("Uk_percent", 4.0) / 100.0
    U2n = tx.get("UkV_secondary", 0.4) * 1000.0

    if U2n == 0 or Sn == 0:
        return 25.0

    Ztx = (Uk * U2n ** 2) / (100 * Sn)
    Zsource = calc_config.get("system", {}).get("Zsource_ohms", 0.005)
    Ztotal = Ztx + Zsource

    if Ztotal == 0:
        return 25.0

    Ik = U2n / (1.732 * Ztotal)
    return Ik / 1000.0


def _fallback_breaker() -> dict:
    """返回默认断路器"""
    return {
        "model": "NSX100N/100A",
        "In": 100, "Icu": 36, "Iop": 80,
        "verification": {"warnings": ["使用默认断路器"]}
    }


def _fallback_cable() -> dict:
    """返回默认电缆"""
    return {
        "model": "YJV-5×25",
        "reason": "使用默认电缆",
        "verification": {"warnings": ["使用默认电缆"]}
    }


def clear_cache():
    """清空缓存"""
    global _LIBRARY_CACHE
    _LIBRARY_CACHE = {}
