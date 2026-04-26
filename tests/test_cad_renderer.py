"""
测试 CAD 渲染引擎
"""
import pytest
import tempfile
import os
from src.model_builder import Panel, Circuit, Reference, Node, NodeType, Port, PortDirection
from src.routing_engine import Connection


def _make_simple_panel():
    """构建带一个回路的简单 Panel"""
    panel = Panel(id="P1", type=NodeType.PANEL, x=100, y=200, width=200, height=100)
    panel.ports = [Port(node_id="P1", direction=PortDirection.OUT, rel_x=0.5, rel_y=1.0)]
    circuit = Circuit(id="C1", type=NodeType.CIRCUIT, x=100, y=70, width=80, height=40)
    circuit.ports = [Port(node_id="C1", direction=PortDirection.IN, rel_x=0.5, rel_y=0.0)]
    panel.children.append(circuit)
    return panel


def _make_connection(panel, circuit):
    """创建连接"""
    return Connection(panel, circuit, [(100, 100), (100, 70)], panel.ports[0], circuit.ports[0])


class TestRenderDwg:
    """测试 DXF 渲染"""

    def test_render_basic(self):
        """基本渲染：创建 DXF 文件"""
        panel = _make_simple_panel()
        connections = [_make_connection(panel, panel.children[0])]

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = os.path.join(tmpdir, "test.dxf")

            from src.cad_renderer import render_dwg
            result = render_dwg(panel, connections, tmp_path)
            assert result is True
            assert os.path.exists(tmp_path)

            # 验证 DXF 可以重新打开
            import ezdxf
            doc = ezdxf.readfile(tmp_path)
            msp = doc.modelspace()
            entities = list(msp)
            # 至少有 Panel 和 Circuit 的图元
            assert len(entities) >= 2

    def test_render_with_xdata(self):
        """验证图元带有 ELEC_SYS XData"""
        panel = _make_simple_panel()
        connections = [_make_connection(panel, panel.children[0])]

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = os.path.join(tmpdir, "test_xdata.dxf")

            from src.cad_renderer import render_dwg
            result = render_dwg(panel, connections, tmp_path)
            assert result is True

            import ezdxf
            doc = ezdxf.readfile(tmp_path)
            msp = doc.modelspace()

            # 检查是否有 ELEC_SYS XData
            found_xdata = False
            for entity in msp:
                if entity.has_xdata("ELEC_SYS"):
                    found_xdata = True
                    break
            assert found_xdata

    def test_incremental_update(self):
        """测试增量更新：打开现有文件，仅删除 ELEC_SYS 图元"""
        panel = _make_simple_panel()
        connections = [_make_connection(panel, panel.children[0])]

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = os.path.join(tmpdir, "test_update.dxf")

            from src.cad_renderer import render_dwg

            # 第一次渲染
            result1 = render_dwg(panel, connections, tmp_path)
            assert result1 is True

            # 添加用户标注（模拟）
            import ezdxf
            doc = ezdxf.readfile(tmp_path)
            msp = doc.modelspace()
            # 添加一个不带 XData 的文字（模拟用户标注）
            user_text = msp.add_text("用户标注", dxfattribs={'height': 10, 'insert': (0, 0)})
            doc.saveas(tmp_path)

            # 第二次渲染（增量更新）
            panel2 = _make_simple_panel()
            panel2.id = "P2"
            connections2 = [_make_connection(panel2, panel2.children[0])]
            result2 = render_dwg(panel2, connections2, tmp_path)
            assert result2 is True

            # 验证用户标注仍然存在
            doc2 = ezdxf.readfile(tmp_path)
            msp2 = doc2.modelspace()
            user_annotations = [e for e in msp2 if not e.has_xdata("ELEC_SYS")]
            assert len(user_annotations) >= 1

    def test_render_reference_node(self):
        """测试渲染 Reference 节点"""
        panel = _make_simple_panel()
        ref = Reference(id="REF1", type=NodeType.REFERENCE, x=100, y=20, width=100, height=60)
        ref.ports = [Port(node_id="REF1", direction=PortDirection.IN, rel_x=0.5, rel_y=0.0)]
        panel.children.append(ref)

        connections = [
            _make_connection(panel, panel.children[0]),
            Connection(panel, ref, [(100, 70), (100, 20)], panel.ports[0], ref.ports[0])
        ]

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = os.path.join(tmpdir, "test_ref.dxf")

            from src.cad_renderer import render_dwg
            result = render_dwg(panel, connections, tmp_path)
            assert result is True

            import ezdxf
            doc = ezdxf.readfile(tmp_path)
            msp = doc.modelspace()
            entities = list(msp)
            # Panel + Circuit + Reference + 2 connections + texts
            assert len(entities) >= 5

    def test_render_with_fm_config(self):
        """测试使用 fm_config 渲染"""
        panel = _make_simple_panel()
        connections = [_make_connection(panel, panel.children[0])]

        fm_config = {
            "panel_block": "PANEL_STANDARD",
            "panel_width": 200,
            "panel_height": 100,
        }

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = os.path.join(tmpdir, "test_fm.dxf")

            from src.cad_renderer import render_dwg
            result = render_dwg(panel, connections, tmp_path, fm_config=fm_config)
            assert result is True
            assert os.path.exists(tmp_path)
