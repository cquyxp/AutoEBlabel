"""
渲染引擎 - 输出 DWG/DXF
使用 ezdxf 库生成 DXF（兼容 AutoCAD）
"""
import logging
from .model_builder import Node, Panel, Circuit, Reference
from .routing_engine import Connection
from typing import List, Dict, Any, Optional
import ezdxf
import os
import json

logger = logging.getLogger(__name__)

APPNAME = "ELEC_SYS"


def _ensure_block_definition(doc, block_name: str, width: float, height: float, description: str = ""):
    """确保块定义存在，不存在则创建一个简单的矩形占位块"""
    if block_name in doc.blocks:
        return doc.blocks[block_name]

    # 创建新块定义
    block = doc.blocks.new(name=block_name, base_point=(0, 0))

    # 绘制矩形轮廓
    points = [
        (0, 0),
        (width, 0),
        (width, -height),
        (0, -height),
        (0, 0)
    ]
    block.add_lwpolyline(points)

    # 添加描述文字（在块内部居中）
    if description:
        block.add_text(
            description,
            dxfattribs={
                'height': min(width, height) * 0.15,
                'insert': (width / 2, -height / 2)
            }
        )

    return block


def _delete_elec_sys_entities(doc):
    """安全删除所有带 ELEC_SYS XData 的图元，保留用户添加的其他内容"""
    msp = doc.modelspace()
    to_delete = []

    for entity in msp:
        if entity.has_xdata(APPNAME):
            to_delete.append(entity)

    for entity in to_delete:
        msp.delete_entity(entity)

    logger.debug(f"已删除 {len(to_delete)} 个旧图元")


def render_dwg(
    root: Node,
    connections: List[Connection],
    output_path: str,
    version: str = "4.0",
    fm_config: Optional[Dict[str, Any]] = None
) -> bool:
    """
    渲染 DXF 文件（DWG 需要 AutoCAD，DXF 是通用格式）
    所有图元附加 XData: APPNAME="ELEC_SYS"
    支持增量更新：打开现有文件，仅删除带 ELEC_SYS 的图元后重绘
    """
    try:
        logger.debug(f"开始渲染: {output_path}")

        # 打开现有文件或创建新文件
        if os.path.exists(output_path):
            doc = ezdxf.readfile(output_path)
            logger.info(f"打开现有文件: {output_path}")
            _delete_elec_sys_entities(doc)
        else:
            doc = ezdxf.new('R2010')
            logger.debug(f"创建新文件: {output_path}")

        msp = doc.modelspace()

        # 确保 APPID 存在
        if APPNAME not in doc.appids:
            doc.appids.new(APPNAME)
            logger.debug(f"注册 APPID: {APPNAME}")

        # 确保块定义存在
        if fm_config:
            _ensure_block_definitions_from_config(doc, fm_config)

        # 递归绘制节点
        node_count = _count_nodes(root)
        logger.debug(f"开始绘制 {node_count} 个节点")
        _draw_node(doc, msp, root, version)

        # 绘制连线
        logger.debug(f"开始绘制 {len(connections)} 条连线")
        for conn in connections:
            _draw_connection(doc, msp, conn, version)

        # 保存
        doc.saveas(output_path)
        logger.info(f"已生成: {output_path}")
        return True
    except Exception as e:
        logger.exception(f"渲染失败: {output_path}")
        return False


def _count_nodes(node: Node) -> int:
    """递归计算节点数量"""
    count = 1
    if isinstance(node, Panel):
        for child in node.children:
            count += _count_nodes(child)
    return count


def _ensure_block_definitions_from_config(doc, fm_config: Dict[str, Any]):
    """从 fm_config 中确保所有需要的块定义都存在"""
    # 主块
    for prefix in ["panel", "circuit", "reference", "fallback"]:
        block_key = f"{prefix}_block"
        w_key = f"{prefix}_width"
        h_key = f"{prefix}_height"
        desc_key = f"{prefix}_description"
        if block_key in fm_config:
            block_name = fm_config[block_key]
            width = fm_config.get(w_key, 100)
            height = fm_config.get(h_key, 50)
            desc = fm_config.get(desc_key, "")
            _ensure_block_definition(doc, block_name, width, height, desc)

    # component_defaults
    for block_name, defaults in fm_config.get("component_defaults", {}).items():
        width = defaults.get("width", 100)
        height = defaults.get("height", 50)
        desc = defaults.get("description", "")
        _ensure_block_definition(doc, block_name, width, height, desc)


def _draw_node(doc, msp, node: Node, version: str):
    """绘制单个节点（优先使用块插入）"""
    entities = []

    # 优先使用块插入
    if hasattr(node, "_block_name") and node._block_name:
        block_name = node._block_name
        if block_name in doc.blocks:
            # 使用块插入
            insert_point = (node.x, node.y)
            block_ref = msp.add_blockref(block_name, insert_point)
            entities.append(block_ref)
        else:
            # 块不存在，回退到矩形
            entities.append(_draw_rectangle_fallback(msp, node))
    else:
        # 没有指定块名，使用矩形
        entities.append(_draw_rectangle_fallback(msp, node))

    # 添加文字标签（独立于块）
    label = node.id
    if isinstance(node, Circuit):
        label += f"\n{node.breaker_model}"
    elif isinstance(node, Reference):
        label += f"\n→{node.ref_system_id}"

    text = msp.add_text(
        label,
        dxfattribs={
            'height': 10,
            'insert': (node.x + node.width / 2, node.y - node.height / 2)
        }
    )
    entities.append(text)

    # 添加 XData
    xdata_dict = {"node_id": node.id, "version": version}
    xdata_json = json.dumps(xdata_dict)

    for entity in entities:
        entity.set_xdata(APPNAME, [(1000, xdata_json)])

    # 递归子节点（Panel 的子节点已在布局引擎定位）
    if isinstance(node, Panel):
        for child in node.children:
            _draw_node(doc, msp, child, version)


def _draw_rectangle_fallback(msp, node: Node):
    """绘制矩形作为回退方案"""
    points = [
        (node.x, node.y),
        (node.x + node.width, node.y),
        (node.x + node.width, node.y - node.height),
        (node.x, node.y - node.height),
        (node.x, node.y)
    ]
    return msp.add_lwpolyline(points)


def _draw_connection(doc, msp, conn: Connection, version: str):
    """绘制连线（折线，支持正交路由的拐点）"""
    if len(conn.path) < 2:
        return

    # 使用 lwpolyline 绘制折线（含拐点）
    polyline = msp.add_lwpolyline(conn.path)

    # 添加 XData
    xdata_dict = {
        "from_node": conn.from_node.id,
        "to_node": conn.to_node.id,
        "version": version
    }
    xdata_json = json.dumps(xdata_dict)

    polyline.set_xdata(APPNAME, [(1000, xdata_json)])
