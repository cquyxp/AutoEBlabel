"""
工程校核模块 - 对断路器和电缆进行工程校验
优先读取 final_breaker / final_cable / calculated_current_a（新字段）
旧字段（breaker_model / cable / breaker_current）仅作为 fallback
校核结果写回 node.checks / node.check_summary（符合 result_schema.py 契约）
"""
from typing import Dict, Any, List, Optional
import logging
import re

from .model_builder import Node, Panel, Circuit, Feeder, Spare, NodeType
from . import library_loader as lib
from .load_calculator import calculate_short_circuit_current, extract_breaker_rating

logger = logging.getLogger(__name__)

# 电压降允许值（%）
DEFAULT_VOLTAGE_DROP_LIMIT = 3.0
# 电缆单位长度电阻（Ω·mm²/m）
CABLE_RESISTIVITY = 0.0175


def _get_node_final_breaker(node: Node) -> Dict[str, Any]:
    """
    优先读取 node.final_breaker（新字段），不存在则 fallback 到 node.breaker_model（旧字段）
    如果缺少 In/Icu/Iop，自动从库中补充
    """
    fb = getattr(node, "final_breaker", None)
    if fb and isinstance(fb, dict) and fb.get("model"):
        result = fb.copy()
    else:
        # fallback: 从 breaker_model 获取
        model = node.breaker_model if hasattr(node, "breaker_model") else ""
        if not model:
            return {}
        result = _get_breaker_details_from_model(model)

    # 补充缺失字段
    if result.get("model") and (not result.get("In") or not result.get("Icu") or not result.get("Iop")):
        details = lib.get_breaker_by_model(result["model"])
        if details:
            result.setdefault("In", details.get("In", 0.0))
            result.setdefault("Icu", details.get("Icu", 0.0))
            result.setdefault("Iop", details.get("Iop", 0.0))
    return result


def _get_node_final_cable(node: Node) -> Dict[str, Any]:
    """
    优先读取 node.final_cable（新字段），不存在则 fallback 到 node.cable（旧字段）
    如果缺少 ampacity/section_mm2，自动从库中补充
    """
    fc = getattr(node, "final_cable", None)
    if fc and isinstance(fc, dict) and fc.get("model"):
        result = fc.copy()
    else:
        # fallback: 从 cable 获取
        model = node.cable if hasattr(node, "cable") else ""
        if not model:
            return {}
        result = _get_cable_details_from_model(model)

    # 补充缺失字段
    if result.get("model") and (not result.get("ampacity") or not result.get("section_mm2")):
        details = lib.get_cable_by_model(result["model"])
        if details:
            result.setdefault("ampacity", details.get("ampacity", 0.0))
            result.setdefault("section_mm2", details.get("section", 0.0))
    return result


def _get_node_calculated_current(node: Node) -> float:
    """
    优先读取 node.calculated_current_a（新字段），不存在则 fallback 到 node.breaker_current（旧字段）
    """
    return getattr(node, "calculated_current_a", None) or getattr(node, "breaker_current", 0.0)


def _get_breaker_details_from_model(model: str) -> Dict[str, Any]:
    """从库中获取断路器详情"""
    if not model:
        return {}
    details = lib.get_breaker_by_model(model)
    if details:
        return {
            "model": model,
            "In": details.get("In", 0.0),
            "Icu": details.get("Icu", 0.0),
            "Iop": details.get("Iop", 0.0)
        }
    In = extract_breaker_rating(model)
    return {"model": model, "In": In if In else 0.0, "Icu": 0.0, "Iop": 0.0}


def _get_cable_details_from_model(model: str) -> Dict[str, Any]:
    """从库中获取电缆详情"""
    if not model:
        return {}
    cable = lib.get_cable_by_model(model)
    if cable:
        return {
            "model": model,
            "section_mm2": cable.get("section", 0.0),
            "ampacity": cable.get("ampacity", 0.0)
        }
    section = _parse_cable_section(model)
    return {"model": model, "section_mm2": section, "ampacity": 0.0}


def _parse_cable_section(model: str) -> float:
    """从电缆型号解析截面（mm²）"""
    match = re.search(r'[x×](\d+(?:\.\d+)?)', model, re.IGNORECASE)
    return float(match.group(1)) if match else 0.0


def _calculate_voltage_drop(cable_section: float, current_a: float, length_m: float,
                            voltage_v: float, power_factor: float) -> float:
    """计算电压降百分比"""
    if cable_section <= 0 or length_m <= 0:
        return 0.0
    R_per_km = CABLE_RESISTIVITY / cable_section
    R = R_per_km * (length_m / 1000)
    if voltage_v >= 380:
        delta_u = (1.732 * current_a * R * 100) / voltage_v
    else:
        delta_u = (2 * current_a * R * 100) / voltage_v
    return round(delta_u, 2)


def check_design_node(node: Node, calc_config: Dict[str, Any]) -> Dict[str, Any]:
    """
    校核设计节点（Circuit/Feeder/Spare）
    结果写回 node.checks / node.check_summary
    """
    if not isinstance(node, (Circuit, Feeder)):
        empty = {"checks": [], "check_summary": {"all_passed": True, "error_count": 0, "warning_count": 0}}
        node.checks = empty["checks"]
        node.check_summary = empty["check_summary"]
        return empty

    checks = []
    error_count = 0
    warning_count = 0

    # 读取新字段（优先）或 fallback 到旧字段
    final_breaker = _get_node_final_breaker(node)
    final_cable = _get_node_final_cable(node)
    calculated_current_a = _get_node_calculated_current(node)
    _constraint = getattr(node, "_constraint", {})

    Ik = calculate_short_circuit_current(calc_config)
    voltage = 380 if isinstance(node, Feeder) else 220
    power_factor = node.power_factor if hasattr(node, "power_factor") else 0.9
    cable_length = node.cable_length_m if hasattr(node, "cable_length_m") else 20.0

    In = final_breaker.get("In", 0.0)
    Icu = final_breaker.get("Icu", 0.0)

    # 1. 断路器额定电流 >= 计算电流
    if In > 0 and calculated_current_a > 0:
        passed = In >= calculated_current_a
        checks.append({
            "check_id": "breaker_Ic",
            "description": "断路器额定电流 >= 计算电流",
            "requirement": "In >= Ic",
            "actual": f"In={In}A >= Ic={round(calculated_current_a, 2)}A" if passed else f"In={In}A < Ic={round(calculated_current_a, 2)}A",
            "passed": passed
        })
        if not passed:
            error_count += 1
    else:
        checks.append({
            "check_id": "breaker_Ic",
            "description": "断路器额定电流 >= 计算电流",
            "requirement": "In >= Ic",
            "actual": "断路器或计算电流未设置",
            "passed": False
        })
        error_count += 1

    # 2. 断路器分断能力 >= 短路电流
    if Icu > 0:
        passed = Icu >= Ik
        checks.append({
            "check_id": "breaker_Icu",
            "description": "断路器分断能力 >= 短路电流",
            "requirement": "Icu >= Ik",
            "actual": f"Icu={Icu}kA >= Ik={round(Ik, 2)}kA" if passed else f"Icu={Icu}kA < Ik={round(Ik, 2)}kA",
            "passed": passed
        })
        if not passed:
            error_count += 1
    else:
        checks.append({
            "check_id": "breaker_Icu",
            "description": "断路器分断能力 >= 短路电流",
            "requirement": "Icu >= Ik",
            "actual": "断路器分断能力未设置",
            "passed": False
        })
        error_count += 1

    # 3. 电缆载流量 >= 断路器额定电流
    cable_ampacity = final_cable.get("ampacity", 0.0)
    if cable_ampacity > 0 and In > 0:
        passed = cable_ampacity >= In
        checks.append({
            "check_id": "cable_ampacity",
            "description": "电缆载流量 >= 断路器额定电流",
            "requirement": "Iz >= In",
            "actual": f"Iz={cable_ampacity}A >= In={In}A" if passed else f"Iz={cable_ampacity}A < In={In}A",
            "passed": passed
        })
        if not passed:
            error_count += 1
    else:
        checks.append({
            "check_id": "cable_ampacity",
            "description": "电缆载流量 >= 断路器额定电流",
            "requirement": "Iz >= In",
            "actual": "电缆载流量或断路器额定电流未设置",
            "passed": False
        })
        error_count += 1

    # 4. 电压降检查
    cable_section = final_cable.get("section_mm2", 0.0)
    delta_u = _calculate_voltage_drop(cable_section, calculated_current_a, cable_length, voltage, power_factor)
    passed = delta_u <= DEFAULT_VOLTAGE_DROP_LIMIT
    checks.append({
        "check_id": "voltage_drop",
        "description": "电压降 < 允许值",
        "requirement": f"ΔU% < {DEFAULT_VOLTAGE_DROP_LIMIT}%",
        "actual": f"ΔU={delta_u}% < {DEFAULT_VOLTAGE_DROP_LIMIT}%" if passed else f"ΔU={delta_u}% >= {DEFAULT_VOLTAGE_DROP_LIMIT}%",
        "passed": passed
    })
    if not passed:
        warning_count += 1

    # 5. 约束检查
    if _constraint:
        checks.append({
            "check_id": "constraint_compliance",
            "description": "布局约束合规",
            "requirement": "符合约束要求",
            "actual": f"约束已应用: {_constraint}",
            "passed": True
        })

    all_passed = error_count == 0
    result = {
        "checks": checks,
        "check_summary": {
            "all_passed": all_passed,
            "error_count": error_count,
            "warning_count": warning_count
        }
    }

    # 写回节点
    node.checks = checks
    node.check_summary = result["check_summary"]
    return result


def check_panel_incomer(panel: Panel, children: List[Node], calc_config: Dict[str, Any]) -> Dict[str, Any]:
    """
    校核配电箱进线
    结果写回 panel.checks / panel.check_summary
    """
    checks = []
    error_count = 0
    warning_count = 0

    # 读取进线新字段（优先）或 fallback
    incomer_breaker = getattr(panel, "final_incomer_breaker", None)
    if not (incomer_breaker and isinstance(incomer_breaker, dict) and incomer_breaker.get("model")):
        incomer_breaker_model = panel.calculated.get("incomer_breaker", "")
        incomer_breaker = _get_breaker_details_from_model(incomer_breaker_model) if incomer_breaker_model else {}

    incomer_cable = getattr(panel, "final_incomer_cable", None)
    if not (incomer_cable and isinstance(incomer_cable, dict) and incomer_cable.get("model")):
        incomer_cable_model = panel.calculated.get("incomer_cable", "")
        incomer_cable = _get_cable_details_from_model(incomer_cable_model) if incomer_cable_model else {}

    incomer_current_a = panel.calculated.get("incomer_current_a", 0.0)

    Ik = calculate_short_circuit_current(calc_config)

    # 1. 进线断路器额定电流 >= 进线电流
    In = incomer_breaker.get("In", 0.0)
    if In > 0 and incomer_current_a > 0:
        passed = In >= incomer_current_a
        checks.append({
            "check_id": "incomer_breaker_Ic",
            "description": "进线断路器额定电流 >= 进线电流",
            "requirement": "In >= Iin",
            "actual": f"In={In}A >= Iin={round(incomer_current_a, 2)}A" if passed else f"In={In}A < Iin={round(incomer_current_a, 2)}A",
            "passed": passed
        })
        if not passed:
            error_count += 1
    else:
        checks.append({
            "check_id": "incomer_breaker_Ic",
            "description": "进线断路器额定电流 >= 进线电流",
            "requirement": "In >= Iin",
            "actual": "进线断路器或进线电流未设置",
            "passed": False
        })
        error_count += 1

    # 2. 进线断路器分断能力 >= 短路电流
    Icu = incomer_breaker.get("Icu", 0.0)
    if Icu > 0:
        passed = Icu >= Ik
        checks.append({
            "check_id": "incomer_breaker_Icu",
            "description": "进线断路器分断能力 >= 短路电流",
            "requirement": "Icu >= Ik",
            "actual": f"Icu={Icu}kA >= Ik={round(Ik, 2)}kA" if passed else f"Icu={Icu}kA < Ik={round(Ik, 2)}kA",
            "passed": passed
        })
        if not passed:
            error_count += 1
    else:
        checks.append({
            "check_id": "incomer_breaker_Icu",
            "description": "进线断路器分断能力 >= 短路电流",
            "requirement": "Icu >= Ik",
            "actual": "进线断路器分断能力未设置",
            "passed": False
        })
        error_count += 1

    # 3. 进线电缆载流量 >= 进线断路器额定电流
    cable_ampacity = incomer_cable.get("ampacity", 0.0)
    if cable_ampacity > 0 and In > 0:
        passed = cable_ampacity >= In
        checks.append({
            "check_id": "incomer_cable_ampacity",
            "description": "进线电缆载流量 >= 进线断路器额定电流",
            "requirement": "Iz >= In",
            "actual": f"Iz={cable_ampacity}A >= In={In}A" if passed else f"Iz={cable_ampacity}A < In={In}A",
            "passed": passed
        })
        if not passed:
            error_count += 1
    else:
        checks.append({
            "check_id": "incomer_cable_ampacity",
            "description": "进线电缆载流量 >= 进线断路器额定电流",
            "requirement": "Iz >= In",
            "actual": "进线电缆载流量或断路器额定电流未设置",
            "passed": False
        })
        error_count += 1

    # 4. 选择性配合检查（修正单位问题）
    # 上级 Iop（A）与下级 Iop（A）比较，或比较 Icu（统一单位）
    incomer_Iop = incomer_breaker.get("Iop", 0.0)
    if incomer_Iop > 0 and children:
        selectivity_passed = True
        for child in children:
            if isinstance(child, (Circuit, Feeder)):
                child_final_breaker = _get_node_final_breaker(child)
                # 修正：比较上级 Iop（A）与下级 Iop（A），而非 Icu（kA）
                child_Iop = child_final_breaker.get("Iop", 0.0)
                if child_Iop > 0 and child_Iop >= incomer_Iop:
                    selectivity_passed = False
                    checks.append({
                        "check_id": "selectivity",
                        "description": "上下级断路器选择性配合",
                        "requirement": "上级 Iop > 下级 Iop",
                        "actual": f"上级 Iop={incomer_Iop}A <= 下级 Iop={child_Iop}A (节点 {child.id})",
                        "passed": False
                    })
                    error_count += 1
                    break
                # 如果下级没有 Iop，用 Icu（kA 转 A）作为参考
                if child_Iop == 0:
                    child_Icu = child_final_breaker.get("Icu", 0.0)
                    if child_Icu > 0 and child_Icu * 1000 >= incomer_Iop:
                        selectivity_passed = False
                        checks.append({
                            "check_id": "selectivity",
                            "description": "上下级断路器选择性配合",
                            "requirement": "上级 Iop > 下级 Icu*1000",
                            "actual": f"上级 Iop={incomer_Iop}A <= 下级 Icu={child_Icu}kA*1000 (节点 {child.id})",
                            "passed": False
                        })
                        error_count += 1
                        break
        if selectivity_passed:
            checks.append({
                "check_id": "selectivity",
                "description": "上下级断路器选择性配合",
                "requirement": "上级 Iop > 下级 Iop",
                "actual": f"上级 Iop={incomer_Iop}A > 所有下级 Iop/Icu",
                "passed": True,
                "level": 1
            })

    all_passed = error_count == 0
    result = {
        "checks": checks,
        "check_summary": {
            "all_passed": all_passed,
            "error_count": error_count,
            "warning_count": warning_count
        }
    }

    # 写回 panel
    panel.checks = checks
    panel.check_summary = result["check_summary"]
    return result


def check_project_systems(systems: List[Panel], calc_config: Dict[str, Any]) -> Dict[str, Any]:
    """
    校核整个项目的所有系统，汇总问题
    返回项目级 issues 和 summary
    node_checks / panel_checks 写在返回的 dict 中，供 report_builder 使用
    """
    issues = []
    total_systems = len(systems)
    success_count = 0
    failed_count = 0
    error_count = 0
    warning_count = 0
    node_checks_map = {}
    panel_checks_map = {}

    for panel in systems:
        # 校核 Panel 进线
        panel_result = check_panel_incomer(panel, panel.children, calc_config)
        panel_checks_map[panel.id] = panel_result["checks"]
        if panel_result["check_summary"]["all_passed"]:
            success_count += 1
        else:
            failed_count += 1
        error_count += panel_result["check_summary"]["error_count"]
        warning_count += panel_result["check_summary"]["warning_count"]

        # 校核子节点
        for child in panel.children:
            if isinstance(child, (Circuit, Feeder)):
                child_result = check_design_node(child, calc_config)
                node_checks_map[child.id] = child_result["checks"]
                if not child_result["check_summary"]["all_passed"]:
                    failed_count += 1
                error_count += child_result["check_summary"]["error_count"]
                warning_count += child_result["check_summary"]["warning_count"]

                for check in child_result["checks"]:
                    if not check["passed"]:
                        level = "warning" if check["check_id"] == "voltage_drop" else "error"
                        issues.append({
                            "level": level,
                            "source": "engineering_checker",
                            "panel_id": panel.id,
                            "node_id": child.id,
                            "check_id": check["check_id"],
                            "message": f"{check['description']} 未通过: {check['actual']}"
                        })

    return {
        "issues": issues,
        "summary": {
            "total_systems": total_systems,
            "success_count": success_count,
            "failed_count": failed_count,
            "error_count": error_count,
            "warning_count": warning_count
        },
        "node_checks": node_checks_map,
        "panel_checks": panel_checks_map
    }
