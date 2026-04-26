"""
测试 ProjectValidator：工程输入校验
"""

import json
import pytest
from src.project_graph import ProjectGraph
from src.project_validator import ProjectValidator, ValidationError


def _write_project(tmp_path, panels_dict, systems_list):
    """辅助函数：写入项目文件"""
    systems_dir = tmp_path / "systems"
    systems_dir.mkdir(exist_ok=True)

    for pid, pdata in panels_dict.items():
        (systems_dir / f"panel_{pid}.json").write_text(
            json.dumps(pdata, ensure_ascii=False), encoding='utf-8'
        )

    project = {"systems": systems_list}
    (tmp_path / "project.json").write_text(
        json.dumps(project, ensure_ascii=False), encoding='utf-8'
    )


def test_no_errors_on_valid_project(tmp_path):
    """合法项目应无错误"""
    al1 = {
        "id": "AL-1", "type": "panel",
        "children": [
            {"id": "C1", "type": "circuit", "design_load_kw": 5.0, "category": "lighting", "phase": "L1"}
        ]
    }
    ap1 = {
        "id": "AP-1", "type": "panel",
        "children": [
            {"id": "F-AL-1", "type": "feeder", "target_panel": "AL-1",
             "design_capacity_kw": 30.0, "capacity_mode": "max"}
        ]
    }
    _write_project(tmp_path, {"AL-1": al1, "AP-1": ap1}, [
        {"id": "AP-1", "file": "systems/panel_AP-1.json"},
        {"id": "AL-1", "file": "systems/panel_AL-1.json"},
    ])

    graph = ProjectGraph(str(tmp_path))
    graph.load()
    validator = ProjectValidator(graph)
    errors = validator.validate()

    assert not validator.has_errors()


def test_duplicate_id(tmp_path):
    """重复 ID 应报错"""
    # AL-1 和 AP-1 都有子节点 ID "C1"（重复）
    al1 = {
        "id": "AL-1", "type": "panel",
        "children": [
            {"id": "C1", "type": "circuit", "design_load_kw": 5.0, "category": "lighting", "phase": "L1"}
        ]
    }
    ap1 = {
        "id": "AP-1", "type": "panel",
        "children": [
            {"id": "C1", "type": "circuit", "design_load_kw": 3.0, "category": "socket", "phase": "L2"}
        ]
    }
    _write_project(tmp_path, {"AL-1": al1, "AP-1": ap1}, [
        {"id": "AP-1", "file": "systems/panel_AP-1.json"},
        {"id": "AL-1", "file": "systems/panel_AL-1.json"},
    ])

    graph = ProjectGraph(str(tmp_path))
    graph.load()
    validator = ProjectValidator(graph)
    errors = validator.validate()

    assert validator.has_errors()
    assert any(e.field == "id" for e in errors)


def test_target_panel_not_found(tmp_path):
    """feeder 指向不存在的 panel 应报错"""
    ap1 = {
        "id": "AP-1", "type": "panel",
        "children": [
            {"id": "F-AL-1", "type": "feeder", "target_panel": "NON-EXIST",
             "design_capacity_kw": 30.0}
        ]
    }
    _write_project(tmp_path, {"AP-1": ap1}, [
        {"id": "AP-1", "file": "systems/panel_AP-1.json"},
    ])

    graph = ProjectGraph(str(tmp_path))
    graph.load()
    validator = ProjectValidator(graph)
    errors = validator.validate()

    assert validator.has_errors()
    assert any("NON-EXIST" in e.message for e in errors)


def test_cycle_detection(tmp_path):
    """循环供电应报错"""
    al1 = {
        "id": "AL-1", "type": "panel",
        "children": [
            {"id": "F-AP-1", "type": "feeder", "target_panel": "AP-1",
             "design_capacity_kw": 30.0}
        ]
    }
    ap1 = {
        "id": "AP-1", "type": "panel",
        "children": [
            {"id": "F-AL-1", "type": "feeder", "target_panel": "AL-1",
             "design_capacity_kw": 30.0}
        ]
    }
    _write_project(tmp_path, {"AL-1": al1, "AP-1": ap1}, [
        {"id": "AP-1", "file": "systems/panel_AP-1.json"},
        {"id": "AL-1", "file": "systems/panel_AL-1.json"},
    ])

    graph = ProjectGraph(str(tmp_path))
    graph.load()
    validator = ProjectValidator(graph)
    errors = validator.validate()

    assert validator.has_errors()
    assert any("循环供电" in e.message for e in errors)


def test_negative_capacity(tmp_path):
    """负容量应报错"""
    al1 = {
        "id": "AL-1", "type": "panel",
        "children": [
            {"id": "C1", "type": "circuit", "design_load_kw": -5.0, "category": "lighting", "phase": "L1"}
        ]
    }
    _write_project(tmp_path, {"AL-1": al1}, [
        {"id": "AL-1", "file": "systems/panel_AL-1.json"},
    ])

    graph = ProjectGraph(str(tmp_path))
    graph.load()
    validator = ProjectValidator(graph)
    errors = validator.validate()

    assert validator.has_errors()
    assert any("不能为负数" in e.message for e in errors)


def test_invalid_capacity_mode(tmp_path):
    """非法 capacity_mode 应报错"""
    ap1 = {
        "id": "AP-1", "type": "panel",
        "children": [
            {"id": "F-AL-1", "type": "feeder", "target_panel": "AL-1",
             "design_capacity_kw": 30.0, "capacity_mode": "invalid_mode"}
        ]
    }
    al1 = {"id": "AL-1", "type": "panel", "children": []}
    _write_project(tmp_path, {"AL-1": al1, "AP-1": ap1}, [
        {"id": "AP-1", "file": "systems/panel_AP-1.json"},
        {"id": "AL-1", "file": "systems/panel_AL-1.json"},
    ])

    graph = ProjectGraph(str(tmp_path))
    graph.load()
    validator = ProjectValidator(graph)
    errors = validator.validate()

    assert validator.has_errors()
    assert any("非法容量模式" in e.message for e in errors)


def test_feeder_missing_target_panel(tmp_path):
    """feeder 未设置 target_panel 应报错"""
    ap1 = {
        "id": "AP-1", "type": "panel",
        "children": [
            {"id": "F-AL-1", "type": "feeder", "design_capacity_kw": 30.0}
        ]
    }
    _write_project(tmp_path, {"AP-1": ap1}, [
        {"id": "AP-1", "file": "systems/panel_AP-1.json"},
    ])

    graph = ProjectGraph(str(tmp_path))
    graph.load()
    validator = ProjectValidator(graph)
    errors = validator.validate()

    assert validator.has_errors()
    assert any("未设置 target_panel" in e.message for e in errors)


def test_valid_phase_warning(tmp_path):
    """非法相位应报 warning"""
    al1 = {
        "id": "AL-1", "type": "panel",
        "children": [
            {"id": "C1", "type": "circuit", "design_load_kw": 5.0, "category": "lighting", "phase": "L4"}
        ]
    }
    _write_project(tmp_path, {"AL-1": al1}, [
        {"id": "AL-1", "file": "systems/panel_AL-1.json"},
    ])

    graph = ProjectGraph(str(tmp_path))
    graph.load()
    validator = ProjectValidator(graph)
    errors = validator.validate()

    assert validator.has_warnings()
    assert any("非法相位" in e.message for e in errors)
