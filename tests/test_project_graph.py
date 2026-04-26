"""
测试 ProjectGraph：全项目供电拓扑
"""

import json
import pytest
from src.project_graph import ProjectGraph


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


def test_load_two_panels_with_feeder(tmp_path):
    """加载包含 feeder 关系的两个配电箱"""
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

    assert "AP-1" in graph.panels
    assert "AL-1" in graph.panels
    assert "F-AL-1" in graph.feeders


def test_topological_sort_bottom_up(tmp_path):
    """自底向上排序：末端箱先处理"""
    al1 = {"id": "AL-1", "type": "panel", "children": []}
    ap1 = {
        "id": "AP-1", "type": "panel",
        "children": [
            {"id": "F-AL-1", "type": "feeder", "target_panel": "AL-1", "design_capacity_kw": 30.0}
        ]
    }
    _write_project(tmp_path, {"AL-1": al1, "AP-1": ap1}, [
        {"id": "AP-1", "file": "systems/panel_AP-1.json"},
        {"id": "AL-1", "file": "systems/panel_AL-1.json"},
    ])

    graph = ProjectGraph(str(tmp_path))
    graph.load()

    order = graph.topological_sort_bottom_up()
    assert order.index("AL-1") < order.index("AP-1")


def test_topological_sort_top_down(tmp_path):
    """自顶向下排序：中间箱先处理"""
    al1 = {"id": "AL-1", "type": "panel", "children": []}
    ap1 = {
        "id": "AP-1", "type": "panel",
        "children": [
            {"id": "F-AL-1", "type": "feeder", "target_panel": "AL-1", "design_capacity_kw": 30.0}
        ]
    }
    _write_project(tmp_path, {"AL-1": al1, "AP-1": ap1}, [
        {"id": "AP-1", "file": "systems/panel_AP-1.json"},
        {"id": "AL-1", "file": "systems/panel_AL-1.json"},
    ])

    graph = ProjectGraph(str(tmp_path))
    graph.load()

    order = graph.topological_sort_top_down()
    assert order.index("AP-1") < order.index("AL-1")


def test_no_cycle(tmp_path):
    """无循环供电时应返回 False"""
    al1 = {"id": "AL-1", "type": "panel", "children": []}
    ap1 = {
        "id": "AP-1", "type": "panel",
        "children": [
            {"id": "F-AL-1", "type": "feeder", "target_panel": "AL-1", "design_capacity_kw": 30.0}
        ]
    }
    _write_project(tmp_path, {"AL-1": al1, "AP-1": ap1}, [
        {"id": "AP-1", "file": "systems/panel_AP-1.json"},
        {"id": "AL-1", "file": "systems/panel_AL-1.json"},
    ])

    graph = ProjectGraph(str(tmp_path))
    graph.load()
    assert not graph.has_cycle()


def test_cycle_detection(tmp_path):
    """存在循环供电时应返回 True"""
    al1 = {
        "id": "AL-1", "type": "panel",
        "children": [
            {"id": "F-AP-1", "type": "feeder", "target_panel": "AP-1", "design_capacity_kw": 30.0}
        ]
    }
    ap1 = {
        "id": "AP-1", "type": "panel",
        "children": [
            {"id": "F-AL-1", "type": "feeder", "target_panel": "AL-1", "design_capacity_kw": 30.0}
        ]
    }
    _write_project(tmp_path, {"AL-1": al1, "AP-1": ap1}, [
        {"id": "AP-1", "file": "systems/panel_AP-1.json"},
        {"id": "AL-1", "file": "systems/panel_AL-1.json"},
    ])

    graph = ProjectGraph(str(tmp_path))
    graph.load()
    assert graph.has_cycle()


def test_get_feeders_for_panel(tmp_path):
    """获取配电箱的所有 feeder"""
    ap1 = {
        "id": "AP-1", "type": "panel",
        "children": [
            {"id": "F-AL-1", "type": "feeder", "target_panel": "AL-1", "design_capacity_kw": 30.0},
            {"id": "F-ALE-1", "type": "feeder", "target_panel": "ALE-1", "design_capacity_kw": 10.0}
        ]
    }
    _write_project(tmp_path, {"AP-1": ap1}, [
        {"id": "AP-1", "file": "systems/panel_AP-1.json"},
    ])

    graph = ProjectGraph(str(tmp_path))
    graph.load()

    feeders = graph.get_feeders_for_panel("AP-1")
    assert len(feeders) == 2
    feeder_ids = {f.id for f in feeders}
    assert feeder_ids == {"F-AL-1", "F-ALE-1"}


def test_get_downstream_panels(tmp_path):
    """获取配电箱的下游面板"""
    al1 = {"id": "AL-1", "type": "panel", "children": []}
    ap1 = {
        "id": "AP-1", "type": "panel",
        "children": [
            {"id": "F-AL-1", "type": "feeder", "target_panel": "AL-1", "design_capacity_kw": 30.0}
        ]
    }
    _write_project(tmp_path, {"AL-1": al1, "AP-1": ap1}, [
        {"id": "AP-1", "file": "systems/panel_AP-1.json"},
        {"id": "AL-1", "file": "systems/panel_AL-1.json"},
    ])

    graph = ProjectGraph(str(tmp_path))
    graph.load()

    # AP-1 的下游是 AL-1
    downstream = graph.get_downstream_panels("AP-1")
    assert "AL-1" in downstream

    # AL-1 无下游
    downstream_al1 = graph.get_downstream_panels("AL-1")
    assert downstream_al1 == []


def test_get_upstream_panels(tmp_path):
    """获取配电箱的上游面板"""
    al1 = {"id": "AL-1", "type": "panel", "children": []}
    ap1 = {
        "id": "AP-1", "type": "panel",
        "children": [
            {"id": "F-AL-1", "type": "feeder", "target_panel": "AL-1", "design_capacity_kw": 30.0}
        ]
    }
    _write_project(tmp_path, {"AL-1": al1, "AP-1": ap1}, [
        {"id": "AP-1", "file": "systems/panel_AP-1.json"},
        {"id": "AL-1", "file": "systems/panel_AL-1.json"},
    ])

    graph = ProjectGraph(str(tmp_path))
    graph.load()

    # AL-1 的上游是 AP-1
    upstream = graph.get_upstream_panels("AL-1")
    assert "AP-1" in upstream
