"""
报告构建器 - 生成符合 result_schema.py 契约的 Project Report
读取新字段（auto_breaker / auto_cable / manual_override / final_breaker / final_cable / checks）
旧字段仅作为 fallback，不能作为主逻辑。
"""
import json
from datetime import datetime
from typing import Dict, Any, List, Optional
from .model_builder import Node, Panel, Circuit, Feeder, Spare, Reference, NodeType, find_node_by_id
from . import library_loader as lib


def _get_node_field(node: Node, field: str, fallback=None):
    """安全读取节点字段，优先新字段，fallback 到旧字段"""
    val = getattr(node, field, None)
    if val is not None and val != "":
        return val
    return fallback


def _get_breaker_summary_from_field(node: Node, field: str) -> Dict[str, Any]:
    """从节点的字段（如 auto_breaker / final_breaker）获取断路器摘要，自动补充缺失字段"""
    val = _get_node_field(node, field)
    if val and isinstance(val, dict) and val.get("model"):
        result = val.copy()
    else:
        # fallback: 尝试从旧字段获取
        if field in ("auto_breaker", "final_breaker"):
            old_model = _get_node_field(node, "breaker_model", "")
            if old_model:
                details = lib.get_breaker_by_model(old_model)
                if details:
                    result = {
                        "model": old_model,
                        "In": details.get("In", 0.0),
                        "Icu": details.get("Icu", 0.0),
                        "Iop": details.get("Iop", 0.0)
                    }
                else:
                    result = {"model": old_model}
            else:
                return {}
        else:
            return {}

    # 补充缺失字段
    if result.get("model"):
        details = lib.get_breaker_by_model(result["model"])
        if details:
            result.setdefault("In", details.get("In", 0.0))
            result.setdefault("Icu", details.get("Icu", 0.0))
            result.setdefault("Iop", details.get("Iop", 0.0))
    return result


def _get_cable_summary_from_field(node: Node, field: str) -> Dict[str, Any]:
    """从节点的字段（如 auto_cable / final_cable）获取电缆摘要，自动补充缺失字段"""
    val = _get_node_field(node, field)
    if val and isinstance(val, dict) and val.get("model"):
        result = val.copy()
    else:
        # fallback: 尝试从旧字段获取
        if field in ("auto_cable", "final_cable"):
            old_model = _get_node_field(node, "cable", "")
            if old_model:
                details = lib.get_cable_by_model(old_model)
                if details:
                    result = {
                        "model": old_model,
                        "section_mm2": details.get("section", 0.0)
                    }
                else:
                    result = {"model": old_model}
            else:
                return {}
        else:
            return {}

    # 补充缺失字段
    if result.get("model"):
        details = lib.get_cable_by_model(result["model"])
        if details:
            result.setdefault("ampacity", details.get("ampacity", 0.0))
            result.setdefault("section_mm2", details.get("section", 0.0))
    return result


def _get_manual_override(node: Node) -> Dict[str, Any]:
    """读取节点的 manual_override 字段"""
    override = _get_node_field(node, "manual_override")
    if override and isinstance(override, dict):
        return override.copy()
    return {}


def _get_checks(node: Node) -> List[Dict[str, Any]]:
    """读取节点的 checks 字段"""
    checks = _get_node_field(node, "checks")
    if checks and isinstance(checks, list):
        return checks
    return []


def _get_check_summary(node: Node) -> Dict[str, Any]:
    """读取节点的 check_summary 字段"""
    summary = _get_node_field(node, "check_summary")
    if summary and isinstance(summary, dict):
        return summary
    checks = _get_checks(node)
    return {
        "all_passed": all(c.get("passed", False) for c in checks) if checks else True,
        "error_count": sum(1 for c in checks if not c.get("passed", True)),
        "warning_count": 0
    }


def _find_roots(panels: List[Panel]) -> List[str]:
    """
    通过拓扑关系查找根节点（不使用 parent_id is None 简单判断）
    根节点是所有没有被其他 Panel 作为子节点引用的 Panel
    """
    all_panel_ids = {p.id for p in panels}
    referenced_as_child = set()
    for panel in panels:
        for child in panel.children:
            if isinstance(child, Panel) and child.id in all_panel_ids:
                referenced_as_child.add(child.id)
    roots = [p.id for p in panels if p.id not in referenced_as_child]
    return roots if roots else [p.id for p in panels[:1]]


def _build_design_node_result(node: Node) -> Dict[str, Any]:
    """
    构建设计节点结果（Design Node Result）
    符合 result_schema.py 中的 Design Node Result 结构
    优先读取新字段，旧字段仅作为 fallback
    """
    if isinstance(node, Circuit):
        return {
            "node_id": node.id,
            "node_type": "circuit",
            "design_load_kw": _get_node_field(node, "design_load_kw", 0.0),
            "demand_factor": _get_node_field(node, "demand_factor", 0.0),
            "power_factor": _get_node_field(node, "power_factor", 0.0),
            "adopted_load_kw": _get_node_field(node, "adopted_load_kw", 0.0),
            "auto_breaker": _get_breaker_summary_from_field(node, "auto_breaker"),
            "auto_cable": _get_cable_summary_from_field(node, "auto_cable"),
            "manual_override": _get_manual_override(node),
            "final_breaker": _get_breaker_summary_from_field(node, "final_breaker"),
            "final_cable": _get_cable_summary_from_field(node, "final_cable"),
            "calculated_current_a": round(_get_node_field(node, "calculated_current_a") or _get_node_field(node, "breaker_current", 0.0), 2),
            "checks": _get_checks(node),
            "check_summary": _get_check_summary(node)
        }
    elif isinstance(node, Feeder):
        return {
            "node_id": node.id,
            "node_type": "feeder",
            "design_capacity_kw": _get_node_field(node, "design_capacity_kw", 0.0),
            "capacity_mode": _get_node_field(node, "capacity_mode", "max"),
            "downstream_load_kw": _get_node_field(node, "downstream_load_kw", 0.0),
            "declared_capacity_kw": _get_node_field(node, "declared_capacity_kw", 0.0),
            "adopted_load_kw": _get_node_field(node, "adopted_load_kw", 0.0),
            "auto_breaker": _get_breaker_summary_from_field(node, "auto_breaker"),
            "auto_cable": _get_cable_summary_from_field(node, "auto_cable"),
            "manual_override": _get_manual_override(node),
            "final_breaker": _get_breaker_summary_from_field(node, "final_breaker"),
            "final_cable": _get_cable_summary_from_field(node, "final_cable"),
            "calculated_current_a": round(_get_node_field(node, "calculated_current_a") or _get_node_field(node, "breaker_current", 0.0), 2),
            "checks": _get_checks(node),
            "check_summary": _get_check_summary(node)
        }
    elif isinstance(node, Spare):
        return {
            "node_id": node.id,
            "node_type": "spare",
            "design_capacity_kw": _get_node_field(node, "design_capacity_kw", 0.0),
            "checks": _get_checks(node),
            "check_summary": _get_check_summary(node)
        }
    return {}


def _build_panel_result(panel: Panel) -> Dict[str, Any]:
    """
    构建配电箱结果（Panel Result）
    符合 result_schema.py 中的 Panel Result 结构
    """
    # 读取进线新字段，fallback 到 calculated
    final_incomer_breaker = _get_node_field(panel, "final_incomer_breaker")
    if not (final_incomer_breaker and isinstance(final_incomer_breaker, dict) and final_incomer_breaker.get("model")):
        incomer_model = panel.calculated.get("incomer_breaker", "")
        if incomer_model:
            details = lib.get_breaker_by_model(incomer_model)
            if details:
                final_incomer_breaker = {
                    "model": incomer_model,
                    "In": details.get("In", 0.0),
                    "Icu": details.get("Icu", 0.0),
                    "Iop": details.get("Iop", 0.0)
                }
            else:
                final_incomer_breaker = {"model": incomer_model}
        else:
            final_incomer_breaker = {}

    final_incomer_cable = _get_node_field(panel, "final_incomer_cable")
    if not (final_incomer_cable and isinstance(final_incomer_cable, dict) and final_incomer_cable.get("model")):
        cable_model = panel.calculated.get("incomer_cable", "")
        if cable_model:
            details = lib.get_cable_by_model(cable_model)
            if details:
                final_incomer_cable = {
                    "model": cable_model,
                    "section_mm2": details.get("section", 0.0)
                }
            else:
                final_incomer_cable = {"model": cable_model}
        else:
            final_incomer_cable = {}

    # 构建子节点结果
    children_results = []
    for child in panel.children:
        if isinstance(child, (Circuit, Feeder, Spare)):
            children_results.append(_build_design_node_result(child))

    return {
        "panel_id": panel.id,
        "system_id": _get_node_field(panel, "system_id", "DEFAULT"),
        "total_load_kw": panel.calculated.get("total_load_kw", 0.0),
        "incomer_current_a": panel.calculated.get("incomer_current_a", 0.0),
        "auto_incomer_breaker": _get_breaker_summary_from_field(panel, "auto_incomer_breaker") or final_incomer_breaker,
        "auto_incomer_cable": _get_cable_summary_from_field(panel, "auto_incomer_cable") or final_incomer_cable,
        "manual_incomer_override": _get_node_field(panel, "manual_incomer_override") or _get_manual_override(panel) or {},
        "final_incomer_breaker": final_incomer_breaker,
        "final_incomer_cable": final_incomer_cable,
        "children": children_results,
        "checks": _get_checks(panel),
        "check_summary": _get_check_summary(panel)
    }


def build_project_report(
    project_meta: Dict[str, Any],
    systems: List[Panel],
    project_checks: Optional[Dict[str, Any]] = None,
    required_blocks: Optional[List[str]] = None
) -> Dict[str, Any]:
    """
    构建整个项目的报告（Project Report）
    符合 result_schema.py 中的 Project Report 结构。

    参数:
        project_meta: 项目元信息，包含 project_name 等
        systems: 按 bottom_up 顺序的 Panel 列表
        project_checks: 项目级校核结果（来自 engineering_checker.check_project_systems）
        required_blocks: 所需 CAD 块清单
    """
    # 默认元数据
    meta = {
        "version": "2.0",
        "project_name": "未命名项目",
        "generated_at": datetime.now().isoformat(),
        "roots": [],
        "distribution_systems": [{"id": "DEFAULT", "name": "普通照明插座系统", "root_panels": []}]
    }
    meta.update(project_meta)

    # 构建系统列表
    systems_result = []
    roots = _find_roots(systems)  # 使用拓扑查找根节点

    for panel in systems:
        panel_result = _build_panel_result(panel)
        panel_result["status"] = "success"  # 暂默认 success
        panel_result["output_file"] = f"{panel.id}.dxf"
        systems_result.append(panel_result)

        # 更新 distribution_systems 中的 root_panels
        if panel.id in roots:
            for ds in meta["distribution_systems"]:
                if ds["id"] == panel.system_id:
                    ds["root_panels"].append(panel.id)

    # 更新 roots
    meta["roots"] = roots

    # 收集 issues
    issues = []
    if project_checks and "issues" in project_checks:
        issues = project_checks["issues"]

    # 汇总 summary
    if project_checks and "summary" in project_checks:
        summary = project_checks["summary"]
    else:
        summary = {
            "total_systems": len(systems),
            "success_count": len(systems),
            "failed_count": 0,
            "error_count": 0,
            "warning_count": 0
        }

    # required_blocks
    if required_blocks is None:
        required_blocks = [f"panel_{p.id}" for p in systems]
        for panel in systems:
            for child in panel.children:
                if isinstance(child, (Circuit, Feeder, Spare)):
                    required_blocks.append(f"{child.type.value}_{child.id}")

    return {
        "version": meta["version"],
        "project_name": meta["project_name"],
        "generated_at": meta["generated_at"],
        "roots": meta["roots"],
        "distribution_systems": meta["distribution_systems"],
        "systems": systems_result,
        "issues": issues,
        "summary": summary,
        "required_blocks": required_blocks
    }


def save_report(report: Dict[str, Any], output_path: str) -> None:
    """保存报告到 JSON 文件"""
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
