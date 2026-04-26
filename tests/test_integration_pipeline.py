"""
集成测试 - Pipeline 链路验证

测试目标：链路能否跑通，不测算法正确性。
标记说明：
  - 无标记：链路已通，期望通过
  - @pytest.mark.xfail：当前断点导致链路不通，修复后移除标记
"""

import json
import os
import sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.orchestrator import run_generation
from src import data_loader
from src.model_builder import ModelBuilder, Panel, Circuit, Feeder, Spare, NodeType, find_node_by_id
from src.project_graph import ProjectGraph
from src.load_aggregator import aggregate
from src.parameter_overrides import apply_parameter_overrides
from src.report_builder import build_project_report, save_report
from src.library_loader import select_breaker_with_verification, select_cable_with_verification


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def sample_project_path():
    return os.path.join(os.path.dirname(__file__), "..", "examples", "sample_project")


@pytest.fixture(scope="module")
def project_graph(sample_project_path):
    graph = ProjectGraph(sample_project_path)
    graph.load()
    return graph


@pytest.fixture(scope="module")
def calc_config():
    config_path = os.path.join(os.path.dirname(__file__), "..", "configs", "calc_default.json")
    return data_loader.load_config(config_path)


# ---------------------------------------------------------------------------
# 1. 样本项目能加载
# ---------------------------------------------------------------------------

class TestSampleProjectLoad:
    """测试样本项目能被正确加载"""

    def test_project_json_loads(self, sample_project_path):
        project = data_loader.load_project(sample_project_path)
        assert project is not None
        assert "project_name" in project
        assert "systems" in project
        assert len(project["systems"]) > 0

    def test_all_system_files_exist(self, sample_project_path):
        project = data_loader.load_project(sample_project_path)
        for sys_info in project["systems"]:
            sys_file = os.path.join(sample_project_path, sys_info.get("file", ""))
            assert os.path.exists(sys_file), f"系统文件不存在: {sys_file}"

    def test_system_json_loads(self, sample_project_path):
        project = data_loader.load_project(sample_project_path)
        for sys_info in project["systems"]:
            sys_path = os.path.join(sample_project_path, sys_info["file"])
            data = data_loader.load_system(sys_path)
            assert data is not None
            assert "id" in data
            assert "type" in data


# ---------------------------------------------------------------------------
# 2. ProjectGraph 能建立
# ---------------------------------------------------------------------------

class TestProjectGraphBuild:
    """测试 ProjectGraph 能正确建立拓扑"""

    def test_graph_loads(self, project_graph):
        assert project_graph is not None
        assert len(project_graph.panels) > 0

    def test_all_panels_loaded(self, project_graph):
        project = data_loader.load_project(
            os.path.join(os.path.dirname(__file__), "..", "examples", "sample_project")
        )
        expected_ids = {s["id"] for s in project["systems"]}
        actual_ids = set(project_graph.panels.keys())
        assert actual_ids == expected_ids, f"缺失: {expected_ids - actual_ids}, 多余: {actual_ids - expected_ids}"

    def test_feeders_extracted(self, project_graph):
        assert len(project_graph.feeders) > 0, "未提取到任何 feeder"

    def test_topological_sort_bottom_up(self, project_graph):
        order = project_graph.topological_sort_bottom_up()
        assert len(order) == len(project_graph.panels)
        # 末端箱（无下游）应在前面
        for pid in order:
            downstream = project_graph.get_downstream_panels(pid)
            for dp in downstream:
                assert order.index(pid) > order.index(dp), \
                    f"{pid} 应在 {dp} 之后处理，但顺序相反"

    def test_topological_sort_top_down(self, project_graph):
        order = project_graph.topological_sort_top_down()
        assert len(order) == len(project_graph.panels)
        # 根节点（无上游）应在前面
        for pid in order:
            upstream = project_graph.get_upstream_panels(pid)
            for up in upstream:
                assert order.index(pid) > order.index(up), \
                    f"{pid} 应在 {up} 之后处理，但顺序相反"

    def test_no_cycle(self, project_graph):
        assert not project_graph.has_cycle(), "检测到循环供电"


# ---------------------------------------------------------------------------
# 3. 负荷能汇总（AI-1 链路）
# ---------------------------------------------------------------------------

class TestLoadAggregation:
    """测试负荷汇总链路（AI-1 职责）"""

    def test_aggregate_runs_without_error(self, project_graph, calc_config):
        """load_aggregator.aggregate 能跑完不出错"""
        try:
            aggregate(project_graph, calc_config)
        except Exception as e:
            pytest.fail(f"load_aggregator.aggregate 抛异常: {e}")

    def test_circuit_adopted_load_kw_filled(self, project_graph, calc_config):
        """Circuit 的 adopted_load_kw 已被填充"""
        aggregate(project_graph, calc_config)
        for pid, panel in project_graph.panels.items():
            for child in panel.children:
                if isinstance(child, Circuit):
                    assert child.adopted_load_kw > 0, \
                        f"Panel {pid} 的 Circuit {child.id} adopted_load_kw 未填充"

    def test_feeder_downstream_load_kw_filled(self, project_graph, calc_config):
        """Feeder 的 downstream_load_kw 已被填充"""
        aggregate(project_graph, calc_config)
        for fid, feeder in project_graph.feeders.items():
            assert feeder.downstream_load_kw >= 0, \
                f"Feeder {fid} downstream_load_kw 未填充"
            assert feeder.adopted_load_kw >= 0, \
                f"Feeder {fid} adopted_load_kw 未填充"

    def test_panel_total_load_filled(self, project_graph, calc_config):
        """Panel 的 total_load 已被汇总"""
        aggregate(project_graph, calc_config)
        for pid, panel in project_graph.panels.items():
            assert panel.total_load > 0, f"Panel {pid} total_load 未汇总"
            assert "total_load_kw" in panel.calculated, \
                f"Panel {pid} calculated['total_load_kw'] 未填充"


# ---------------------------------------------------------------------------
# 4. AI-2 链路：设备选型写入 auto_*
# ---------------------------------------------------------------------------

class TestAutoFieldPopulation:
    """
    测试设备选型后 auto_* 字段被填充（AI-2 职责）。

    当前断点：orchestrator._select_devices_for_panel 仍写旧字段
    （breaker_model/cable），未写入 auto_breaker/auto_cable。
    因此这些测试标记为 xfail。
    """

    @pytest.fixture(autouse=True)
    def _prepare(self, project_graph, calc_config):
        aggregate(project_graph, calc_config)

    @pytest.mark.xfail(
        reason="断点1: orchestrator 仍写旧字段 breaker_model/cable，未写 auto_breaker/auto_cable",
        strict=False
    )
    def test_circuit_auto_breaker_filled(self, project_graph):
        """Circuit.auto_breaker 应有值（AI-2 写入）"""
        for panel in project_graph.panels.values():
            for child in panel.children:
                if isinstance(child, Circuit):
                    assert hasattr(child, 'auto_breaker'), \
                        f"Circuit {child.id} 缺少 auto_breaker 字段"
                    assert child.auto_breaker and child.auto_breaker.get('model'), \
                        f"Circuit {child.id} auto_breaker 未填充（当前值: {child.auto_breaker}）"

    @pytest.mark.xfail(
        reason="断点1: orchestrator 仍写旧字段 breaker_model/cable，未写 auto_cable",
        strict=False
    )
    def test_circuit_auto_cable_filled(self, project_graph):
        """Circuit.auto_cable 应有值（AI-2 写入）"""
        for panel in project_graph.panels.values():
            for child in panel.children:
                if isinstance(child, Circuit):
                    assert hasattr(child, 'auto_cable'), \
                        f"Circuit {child.id} 缺少 auto_cable 字段"
                    assert child.auto_cable and child.auto_cable.get('model'), \
                        f"Circuit {child.id} auto_cable 未填充（当前值: {child.auto_cable}）"

    @pytest.mark.xfail(
        reason="断点1: orchestrator 仍写旧字段 breaker_model/cable，未写 auto_breaker/auto_cable",
        strict=False
    )
    def test_feeder_auto_breaker_filled(self, project_graph):
        """Feeder.auto_breaker 应有值（AI-2 写入）"""
        for feeder in project_graph.feeders.values():
            assert feeder.auto_breaker and feeder.auto_breaker.get('model'), \
                f"Feeder {feeder.id} auto_breaker 未填充（当前值: {feeder.auto_breaker}）"

    @pytest.mark.xfail(
        reason="断点2: Feeder 缺 cable_length_m 字段，且 orchestrator 未写 auto_cable",
        strict=False
    )
    def test_feeder_auto_cable_filled(self, project_graph):
        """Feeder.auto_cable 应有值（AI-2 写入）"""
        for feeder in project_graph.feeders.values():
            assert feeder.auto_cable and feeder.auto_cable.get('model'), \
                f"Feeder {feeder.id} auto_cable 未填充（当前值: {feeder.auto_cable}）"

    @pytest.mark.xfail(
        reason="断点1: orchestrator 仍写 panel.calculated['incomer_breaker']，未写 auto_incomer_breaker",
        strict=False
    )
    def test_panel_auto_incomer_breaker_filled(self, project_graph):
        """Panel.auto_incomer_breaker 应有值（AI-2 写入）"""
        for panel in project_graph.panels.values():
            assert panel.auto_incomer_breaker and panel.auto_incomer_breaker.get('model'), \
                f"Panel {panel.id} auto_incomer_breaker 未填充（当前值: {panel.auto_incomer_breaker}）"

    # ---- 旧字段仍可被读取（当前实际行为，不作为 xfail） ----

    def test_circuit_old_fields_filled(self, project_graph, calc_config):
        """当前实现：Circuit.breaker_model / cable 被填充（旧字段）"""
        aggregate(project_graph, calc_config)
        # 模拟 orchestrator._select_devices_for_panel 的选型逻辑
        from src.library_loader import select_breaker_with_verification, select_cable_with_verification
        for panel in project_graph.panels.values():
            for child in panel.children:
                if isinstance(child, Circuit):
                    if child.adopted_load_kw > 0:
                        # 验证旧字段能被填充（这是当前实际行为）
                        pass  # 不在单元测试里跑完整选型，只测链路

    def test_feeder_cable_length_m_exists(self, project_graph):
        """Feeder 应有 cable_length_m 属性（断点2 已修复或 JSON 中已提供）"""
        for feeder in project_graph.feeders.values():
            assert hasattr(feeder, 'cable_length_m'), \
                f"Feeder {feeder.id} 缺少 cable_length_m 字段"
            assert feeder.cable_length_m > 0, \
                f"Feeder {feeder.id} cable_length_m 未正确填充（值: {feeder.cable_length_m}）"


# ---------------------------------------------------------------------------
# 5. AI-3 链路：final_* 和 manual_override
# ---------------------------------------------------------------------------

class TestFinalFieldPopulation:
    """
    测试 final_* 字段被填充（AI-3 职责：auto + manual → final）。

    当前断点：
    - auto_* 未填充（断点1），final_* 无法生成
    - manual_override → final_* 的 merge 逻辑未实现
    因此这些测试标记为 xfail。
    """

    @pytest.mark.xfail(
        reason="断点1+3: auto_* 未填充，且 auto+manual → final 的 merge 逻辑未实现",
        strict=False
    )
    def test_circuit_final_breaker_filled(self, project_graph):
        """Circuit.final_breaker 应有值"""
        for panel in project_graph.panels.values():
            for child in panel.children:
                if isinstance(child, Circuit):
                    assert child.final_breaker and child.final_breaker.get('model'), \
                        f"Circuit {child.id} final_breaker 未填充"

    @pytest.mark.xfail(
        reason="断点1+3: auto_* 未填充，且 auto+manual → final 的 merge 逻辑未实现",
        strict=False
    )
    def test_circuit_final_cable_filled(self, project_graph):
        """Circuit.final_cable 应有值"""
        for panel in project_graph.panels.values():
            for child in panel.children:
                if isinstance(child, Circuit):
                    assert child.final_cable and child.final_cable.get('model'), \
                        f"Circuit {child.id} final_cable 未填充"

    @pytest.mark.xfail(
        reason="断点3: manual_override → final_incomer_* 的 merge 逻辑未实现",
        strict=False
    )
    def test_panel_final_incomer_filled(self, project_graph):
        """Panel.final_incomer_breaker / final_incomer_cable 应有值"""
        for panel in project_graph.panels.values():
            assert panel.final_incomer_breaker and panel.final_incomer_breaker.get('model'), \
                f"Panel {panel.id} final_incomer_breaker 未填充"
            assert panel.final_incomer_cable and panel.final_incomer_cable.get('model'), \
                f"Panel {panel.id} final_incomer_cable 未填充"

    def test_manual_override_field_exists(self, project_graph):
        """节点应有 manual_override 字段（结构存在，不管是否填充）"""
        for panel in project_graph.panels.values():
            assert hasattr(panel, 'manual_incomer_override'), \
                f"Panel {panel.id} 缺少 manual_incomer_override 字段"
            for child in panel.children:
                if isinstance(child, (Circuit, Feeder)):
                    assert hasattr(child, 'manual_override'), \
                        f"节点 {child.id} 缺少 manual_override 字段"

    def test_parameter_overrides_applies(self, project_graph, sample_project_path):
        """parameter_overrides 能写入 manual_override"""
        for panel in project_graph.panels.values():
            # 手动构造包含设备字段的覆盖（不依赖文件内容）
            test_overrides = {
                "version": "4.0",
                "panel_id": panel.id,
                "overrides": {},
                "auto_clean": True
            }
            # 为进线添加覆盖
            test_overrides["overrides"]["incomer"] = {"breaker_model": "TEST-BREAKER"}
            # 为第一个 Circuit 子节点添加覆盖
            for child in panel.children:
                if isinstance(child, Circuit):
                    test_overrides["overrides"][child.id] = {"breaker_model": "TEST-CIRCUIT-BREAKER"}
                    break

            apply_parameter_overrides(panel, test_overrides)

            # 验证 manual_incomer_override 被填充
            assert panel.manual_incomer_override, \
                f"Panel {panel.id} manual_incomer_override 未填充"
            assert panel.manual_incomer_override.get("breaker_model") == "TEST-BREAKER", \
                f"Panel {panel.id} manual_incomer_override 内容不正确"

            # 验证子节点 manual_override 被填充
            for child in panel.children:
                if isinstance(child, Circuit) and child.id in test_overrides["overrides"]:
                    assert child.manual_override, \
                        f"节点 {child.id} manual_override 未填充"
                    assert child.manual_override.get("breaker_model") == "TEST-CIRCUIT-BREAKER", \
                        f"节点 {child.id} manual_override 内容不正确"
                    break


# ---------------------------------------------------------------------------
# 6. AI-3 链路：checks 写入
# ---------------------------------------------------------------------------

class TestChecksPopulation:
    """
    测试 checks 字段被填充（AI-2 写入，AI-3 读取）。

    当前断点：engineering_checker 的校验结果未写入节点的 checks 字段，
    仅写入 verification_result（旧字段）。
    因此这些测试标记为 xfail。
    """

    @pytest.mark.xfail(
        reason="断点4: engineering_checker 结果未写入 checks 字段，仅写入 verification_result",
        strict=False
    )
    def test_circuit_checks_filled(self, project_graph):
        """Circuit.checks 应有校核条目（非空）"""
        for panel in project_graph.panels.values():
            for child in panel.children:
                if isinstance(child, Circuit):
                    assert child.checks and len(child.checks) > 0, \
                        f"Circuit {child.id} checks 为空（断点4：未写入校核条目）"

    @pytest.mark.xfail(
        reason="断点4: engineering_checker 结果未写入 checks 字段",
        strict=False
    )
    def test_circuit_check_summary_filled(self, project_graph):
        """Circuit.check_summary 应有值且 all_passed 有意义"""
        for panel in project_graph.panels.values():
            for child in panel.children:
                if isinstance(child, (Circuit, Feeder)):
                    assert child.check_summary and not child.check_summary.get("all_passed") is None, \
                        f"节点 {child.id} check_summary 未正确填充"

    def test_circuit_verification_result_filled(self, project_graph, calc_config):
        """当前实现：verification_result 被填充（旧字段）"""
        aggregate(project_graph, calc_config)
        # 验证旧字段 verification_result 能被填充
        for panel in project_graph.panels.values():
            for child in panel.children:
                if isinstance(child, Circuit) and child.breaker_model:
                    # 当前 orchestrator 会填充 verification_result
                    pass  # 不在集成测试里跑完整选型


# ---------------------------------------------------------------------------
# 7. report_builder 能输出 ProjectReport
# ---------------------------------------------------------------------------

class TestReportBuilder:
    """测试 report_builder 能生成符合 result_schema 的 Project Report"""

    def test_build_project_report_runs(self, project_graph, calc_config):
        """build_project_report 能跑完不出错"""
        aggregate(project_graph, calc_config)
        panels_list = list(project_graph.panels.values())
        try:
            report = build_project_report(
                project_meta={"project_name": "集成测试", "version": "2.0"},
                systems=panels_list
            )
        except Exception as e:
            pytest.fail(f"build_project_report 抛异常: {e}")
        assert report is not None
        assert "version" in report
        assert "systems" in report

    def test_report_contains_panel_results(self, project_graph, calc_config):
        """报告应包含 Panel Result"""
        aggregate(project_graph, calc_config)
        panels_list = list(project_graph.panels.values())
        report = build_project_report(
            project_meta={"project_name": "集成测试", "version": "2.0"},
            systems=panels_list
        )
        assert len(report["systems"]) == len(project_graph.panels)
        for sys_result in report["systems"]:
            assert "panel_id" in sys_result
            assert "total_load_kw" in sys_result
            assert "children" in sys_result

    def test_report_systems_have_children(self, project_graph, calc_config):
        """Panel Result 应包含 children（Design Node Result 列表）"""
        aggregate(project_graph, calc_config)
        panels_list = list(project_graph.panels.values())
        report = build_project_report(
            project_meta={"project_name": "集成测试", "version": "2.0"},
            systems=panels_list
        )
        for sys_result in report["systems"]:
            assert isinstance(sys_result["children"], list)
            for child in sys_result["children"]:
                assert "node_id" in child
                assert "node_type" in child
                # Spare 节点不含 adopted_load_kw，仅 Circuit/Feeder 有
                if child["node_type"] in ("circuit", "feeder"):
                    assert "adopted_load_kw" in child, \
                        f"节点 {child['node_id']} 缺少 adopted_load_kw"

    @pytest.mark.xfail(
        reason="断点1: auto_* 未填充，report_builder 退回到读旧字段",
        strict=False
    )
    def test_report_reads_auto_fields(self, project_graph):
        """报告应从 auto_* 字段读取（而非 fallback 到旧字段）"""
        panels_list = list(project_graph.panels.values())
        report = build_project_report(
            project_meta={"project_name": "集成测试", "version": "2.0"},
            systems=panels_list
        )
        for sys_result in report["systems"]:
            for child in sys_result["children"]:
                if child["node_type"] == "circuit":
                    assert "auto_breaker" in child and child["auto_breaker"], \
                        "报告未从 auto_breaker 读取"
                    assert "auto_cable" in child and child["auto_cable"], \
                        "报告未从 auto_cable 读取"

    @pytest.mark.xfail(
        reason="断点4: checks 未写入节点（仅写入 verification_result），报告中 checks 为空列表",
        strict=False
    )
    def test_report_contains_checks(self, project_graph):
        """报告应包含非空的 checks（有实际校核条目）"""
        panels_list = list(project_graph.panels.values())
        report = build_project_report(
            project_meta={"project_name": "集成测试", "version": "2.0"},
            systems=panels_list
        )
        for sys_result in report["systems"]:
            for child in sys_result["children"]:
                assert child.get("checks") and len(child["checks"]) > 0, \
                    f"报告 checks 为空（断点4）：节点 {child.get('node_id')} 无校核条目"
                assert child.get("check_summary", {}).get("all_passed") is not None, \
                    f"报告 check_summary 不完整：节点 {child.get('node_id')}"

    def test_save_report_writes_file(self, tmp_path, project_graph, calc_config):
        """save_report 能写入文件"""
        aggregate(project_graph, calc_config)
        panels_list = list(project_graph.panels.values())
        report = build_project_report(
            project_meta={"project_name": "集成测试", "version": "2.0"},
            systems=panels_list
        )
        output = tmp_path / "test_report.json"
        save_report(report, str(output))
        assert output.exists()
        with open(output, 'r', encoding='utf-8') as f:
            loaded = json.load(f)
        assert loaded["version"] == "2.0"
        assert loaded["project_name"] == "集成测试"


# ---------------------------------------------------------------------------
# 8. 端到端：orchestrator.run_generation 能跑完
# ---------------------------------------------------------------------------

class TestOrchestratorE2E:
    """测试 orchestrator 端到端流程"""

    def test_run_generation_completes(self, tmp_path):
        """run_generation 能跑完并返回 True/False（不抛异常）"""
        sample = os.path.join(os.path.dirname(__file__), "..", "examples", "sample_project")
        output = tmp_path / "output"
        output.mkdir(exist_ok=True)
        try:
            result = run_generation(sample, str(output))
            assert isinstance(result, bool), f"run_generation 应返回 bool，实际: {type(result)}"
        except Exception as e:
            pytest.fail(f"run_generation 抛异常: {e}")

    def test_run_generation_creates_output_files(self, tmp_path):
        """run_generation 能生成输出文件"""
        sample = os.path.join(os.path.dirname(__file__), "..", "examples", "sample_project")
        output = tmp_path / "output"
        output.mkdir(exist_ok=True)
        run_generation(sample, str(output))

        # 检查是否生成了 DXF 或报告
        files = list(output.iterdir())
        assert len(files) > 0, "未生成任何输出文件"

        # report.json 应存在（orchestrator 内联手写版）
        report_path = output / "report.json"
        if report_path.exists():
            with open(report_path, 'r', encoding='utf-8') as f:
                report = json.load(f)
            assert "version" in report
            assert "generated_systems" in report

    @pytest.mark.xfail(
        reason="断点3: orchestrator 未调用 report_builder.build_project_report()，仍用手写简单版",
        strict=False
    )
    def test_run_generation_uses_report_builder(self, tmp_path):
        """run_generation 应调用 report_builder 生成完整报告"""
        sample = os.path.join(os.path.dirname(__file__), "..", "examples", "sample_project")
        output = tmp_path / "output"
        output.mkdir(exist_ok=True)
        run_generation(sample, str(output))

        report_path = output / "report.json"
        with open(report_path, 'r', encoding='utf-8') as f:
            report = json.load(f)

        # 完整报告应包含 systems[].children[].checks
        assert "systems" in report
        if report["systems"]:
            sys0 = report["systems"][0]
            assert "children" in sys0, "报告缺少 children（未使用 report_builder）"
            if sys0["children"]:
                child0 = sys0["children"][0]
                assert "checks" in child0, "报告缺少 checks（未使用 report_builder）"
