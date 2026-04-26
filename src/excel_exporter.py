"""
Excel 负荷表导出
"""
import logging
from typing import Optional

from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, Border, Side, PatternFill
from openpyxl.utils import get_column_letter

from .model_builder import Panel, Circuit, Reference, NodeType

logger = logging.getLogger(__name__)

# 样式常量
_HEADER_FONT = Font(name="微软雅黑", size=14, bold=True)
_SUB_HEADER_FONT = Font(name="微软雅黑", size=11, bold=True)
_TABLE_HEADER_FONT = Font(name="微软雅黑", size=10, bold=True, color="FFFFFF")
_TABLE_HEADER_FILL = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
_NORMAL_FONT = Font(name="微软雅黑", size=10)
_THIN_BORDER = Border(
    left=Side(style="thin"),
    right=Side(style="thin"),
    top=Side(style="thin"),
    bottom=Side(style="thin"),
)
_CENTER_ALIGN = Alignment(horizontal="center", vertical="center", wrap_text=True)
_LEFT_ALIGN = Alignment(horizontal="left", vertical="center", wrap_text=True)

# 列定义: (表头文本, 字段宽度)
_COLUMNS = [
    ("回路编号", 12),
    ("负荷(kW)", 12),
    ("类型", 10),
    ("相序", 8),
    ("计算电流(A)", 14),
    ("断路器型号", 16),
    ("电缆规格", 16),
]


def export_load_schedule(model: Panel, output_path: str) -> bool:
    """
    将配电箱负荷表导出为 Excel (.xlsx) 文件。

    Args:
        model: 已完成负荷计算的 Panel 对象
        output_path: 输出 .xlsx 文件的完整路径

    Returns:
        True 表示成功，False 表示失败
    """
    try:
        wb = Workbook()
        ws = wb.active
        ws.title = "负荷表"

        row = 1

        # --- 项目名称和配电箱编号标题 ---
        row = _write_title(ws, row, model)

        # --- 配电箱汇总信息 ---
        row = _write_summary(ws, row, model)

        # 空一行
        row += 1

        # --- 负荷明细表 ---
        row = _write_table_header(ws, row)
        row = _write_table_rows(ws, row, model)
        _auto_column_width(ws)

        wb.save(output_path)
        logger.info(f"已导出负荷表: {output_path}")
        return True

    except Exception as e:
        logger.error(f"导出负荷表失败: {e}")
        return False


def _write_title(ws, row: int, model: Panel) -> int:
    """写入项目名称和配电箱编号标题"""
    panel_id = model.id
    ws.merge_cells(
        start_row=row, start_column=1,
        end_row=row, end_column=len(_COLUMNS)
    )
    cell = ws.cell(row=row, column=1, value=f"配电箱负荷表 - {panel_id}")
    cell.font = _HEADER_FONT
    cell.alignment = Alignment(horizontal="center", vertical="center")
    return row + 1


def _write_summary(ws, row: int, model: Panel) -> int:
    """写入配电箱汇总信息"""
    calc = model.calculated
    total_load = calc.get("total_load_kw", model.total_load)
    incomer_current = calc.get("incomer_current_a", "")
    incomer_breaker = calc.get("incomer_breaker", "")
    incomer_cable = calc.get("incomer_cable", "")

    summary_items = [
        ("配电箱编号", model.id),
        ("总负荷(kW)", f"{total_load}" if total_load else ""),
        ("进线电流(A)", f"{incomer_current}" if incomer_current else ""),
        ("进线断路器", incomer_breaker),
        ("进线电缆", incomer_cable),
    ]

    for label, value in summary_items:
        cell_label = ws.cell(row=row, column=1, value=label)
        cell_label.font = _SUB_HEADER_FONT
        cell_label.alignment = _LEFT_ALIGN

        ws.merge_cells(
            start_row=row, start_column=2,
            end_row=row, end_column=len(_COLUMNS)
        )
        cell_value = ws.cell(row=row, column=2, value=value)
        cell_value.font = _NORMAL_FONT
        cell_value.alignment = _LEFT_ALIGN
        row += 1

    return row


def _write_table_header(ws, row: int) -> int:
    """写入明细表表头"""
    for col_idx, (header_text, _) in enumerate(_COLUMNS, start=1):
        cell = ws.cell(row=row, column=col_idx, value=header_text)
        cell.font = _TABLE_HEADER_FONT
        cell.fill = _TABLE_HEADER_FILL
        cell.alignment = _CENTER_ALIGN
        cell.border = _THIN_BORDER
    return row + 1


def _write_table_rows(ws, row: int, model: Panel) -> int:
    """写入明细表数据行"""
    for child in model.children:
        if isinstance(child, Circuit):
            values = [
                child.id,
                child.load,
                child.category,
                child.phase,
                round(child.breaker_current, 2) if child.breaker_current else "",
                child.breaker_model,
                child.cable,
            ]
        elif isinstance(child, Reference):
            values = [
                child.ref_system_id or child.id,
                child.aggregated_load,
                "引用", "", "", "", "",
            ]
        else:
            continue

        for col_idx, value in enumerate(values, start=1):
            cell = ws.cell(row=row, column=col_idx, value=value)
            cell.font = _NORMAL_FONT
            cell.alignment = _CENTER_ALIGN if col_idx != 1 else _LEFT_ALIGN
            cell.border = _THIN_BORDER
        row += 1

    return row


def _auto_column_width(ws):
    """根据列定义自动设置列宽"""
    for col_idx, (_, width) in enumerate(_COLUMNS, start=1):
        col_letter = get_column_letter(col_idx)
        ws.column_dimensions[col_letter].width = width
