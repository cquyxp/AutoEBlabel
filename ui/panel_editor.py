"""
配电箱编辑器
"""
import os
import json
from typing import Optional, Dict, Any
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QComboBox, QHeaderView,
    QGroupBox, QFormLayout, QDoubleSpinBox, QMessageBox, QFrame,
    QDialog, QListWidget, QDialogButtonBox
)
from PySide6.QtCore import Qt, Slot, Signal
from PySide6.QtGui import QColor

from src import library_loader


class CircuitTable(QTableWidget):
    """回路表格控件"""

    data_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)

        self.project_path: Optional[str] = None
        self.circuits: list[Dict[str, Any]] = []
        self.overridden_fields: dict = {}
        self._is_loading = False

        self._init_ui()

    def _init_ui(self):
        """初始化 UI"""
        # 列：#、回路ID、类型、负荷、相位、断路器、电缆、计算电流(A)、断路器校验、电缆校验、备注
        self.setColumnCount(15)
        self.setHorizontalHeaderLabels(["#", "回路ID", "类型", "负荷(kW)", "相位", "断路器", "断路器状态", "电缆", "电缆状态", "计算电流(A)", "断路器校验", "电缆校验", "备注", "操作"])

        # 列宽调整
        header = self.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(8, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(9, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(10, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(11, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(12, QHeaderView.Stretch)
        header.setSectionResizeMode(13, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(14, QHeaderView.ResizeToContents)

        # 单元格改变信号
        self.cellChanged.connect(self._on_cell_changed)

    def load_circuits(self, project_path: str, children: list[Dict[str, Any]], overrides_data: dict = None):
        """加载回路，合并覆盖数据"""
        self.project_path = project_path
        self.circuits = children.copy()
        self.overrides_data = overrides_data or {"overrides": {}}
        self.overridden_fields = {}
        overrides = self.overrides_data.get("overrides", {})
        for circuit in self.circuits:
            circuit_id = circuit.get("id", "")
            if circuit_id in overrides:
                self.overridden_fields[circuit_id] = list(overrides[circuit_id].keys())

        for circuit in self.circuits:
            if circuit.get("type") == "circuit" and not circuit.get("breaker_model"):
                self._auto_calculate_single(circuit)

        self._refresh_table()

    def get_circuits(self) -> list[Dict[str, Any]]:
        """获取回路数据"""
        return self.circuits

    def _refresh_table(self):
        """刷新表格"""
        self._is_loading = True
        self.blockSignals(True)
        self.setRowCount(len(self.circuits))

        phase_counter = {"L1": 0, "L2": 0, "L3": 0}

        for i, circuit in enumerate(self.circuits):
            # 序号
            self.setItem(i, 0, QTableWidgetItem(str(i + 1)))

            # 回路ID
            circuit_id = circuit.get("id", "")
            self.setItem(i, 1, QTableWidgetItem(circuit_id))

            # 引用回路特殊处理
            if circuit.get("type") == "reference":
                self.setItem(i, 2, QTableWidgetItem("引用"))
                self.setItem(i, 3, QTableWidgetItem("-"))
                self.setItem(i, 4, QTableWidgetItem("-"))
                self.setItem(i, 5, QTableWidgetItem("-"))
                self.setItem(i, 6, QTableWidgetItem("-"))
                self.setItem(i, 12, QTableWidgetItem(circuit.get("ref_system", "")))
                # 灰色显示
                for j in range(13):
                    item = self.item(i, j)
                    if item:
                        item.setBackground(QColor(240, 240, 240))
                continue

            # 类型（下拉）
            type_combo = QComboBox()
            type_combo.addItems(["普通照明", "应急照明", "普通插座", "消防插座", "普通电力", "消防电力", "备用"])
            # 设置当前类型
            circuit_type = circuit.get("category", "lighting")
            type_map = {
                "lighting": "普通照明",
                "socket": "普通插座",
                "power": "普通电力",
                "spare": "备用"
            }
            # 检查更细分类
            if circuit_type == "lighting":
                if "emergency" in circuit.get("description", ""):
                    type_combo.setCurrentText("应急照明")
                else:
                    type_combo.setCurrentText("普通照明")
            elif circuit_type == "socket":
                if "fire" in circuit.get("description", ""):
                    type_combo.setCurrentText("消防插座")
                else:
                    type_combo.setCurrentText("普通插座")
            elif circuit_type == "power":
                if "fire" in circuit.get("description", ""):
                    type_combo.setCurrentText("消防电力")
                else:
                    type_combo.setCurrentText("普通电力")
            else:
                type_combo.setCurrentText(type_map.get(circuit_type, "普通照明"))
            type_combo.currentTextChanged.connect(lambda _, idx=i: self._on_type_changed(idx))
            self.setCellWidget(i, 2, type_combo)

            # 负荷（可编辑）
            load = circuit.get("load", 1.0) if circuit.get("type") != "reference" else 0.0
            load_spin = QDoubleSpinBox()
            load_spin.setRange(0.0, 1000.0)
            load_spin.setSingleStep(0.5)
            load_spin.setValue(load)
            load_spin.setDecimals(1)
            load_spin.valueChanged.connect(lambda _, idx=i: self._on_load_changed(idx))
            self.setCellWidget(i, 3, load_spin)

            # 相位（选择，自动分配）
            phase_combo = QComboBox()
            phase_combo.addItems(["L1", "L2", "L3", "3P"])
            phase = circuit.get("phase", "L1")
            if circuit.get("type") == "reference":
                phase_combo.setEnabled(False)
            else:
                phase_combo.currentTextChanged.connect(lambda _, idx=i: self._on_phase_changed(idx))
            phase_combo.setCurrentText(phase)
            self.setCellWidget(i, 4, phase_combo)

            # 断路器（下拉选库）
            breaker_combo = QComboBox()
            breaker_combo.addItems(library_loader.get_all_breaker_models())
            if circuit.get("type") == "reference":
                breaker_combo.setEnabled(False)
            else:
                breaker_combo.currentTextChanged.connect(lambda _, idx=i: self._on_breaker_changed(idx))
            breaker_model = circuit.get("breaker_model", "")
            if breaker_model:
                breaker_combo.setCurrentText(breaker_model)
            self.setCellWidget(i, 5, breaker_combo)

            # 断路器状态（自动/手动）
            circuit_id = circuit.get("id", "")
            brk_status = QTableWidgetItem()
            if circuit_id in self.overridden_fields and "breaker_model" in self.overridden_fields[circuit_id]:
                brk_status.setText("手动")
                brk_status.setBackground(QColor(255, 255, 200))
            else:
                brk_status.setText("自动")
                brk_status.setBackground(QColor(200, 255, 200))
            self.setItem(i, 6, brk_status)

            # 电缆（下拉选库）
            cable_combo = QComboBox()
            cable_combo.addItems(library_loader.get_all_cable_models())
            if circuit.get("type") == "reference":
                cable_combo.setEnabled(False)
            else:
                cable_combo.currentTextChanged.connect(lambda _, idx=i: self._on_cable_changed(idx))
            cable_model = circuit.get("cable", "")
            if cable_model:
                cable_combo.setCurrentText(cable_model)
            self.setCellWidget(i, 7, cable_combo)

            # 电缆状态（自动/手动）
            cable_status = QTableWidgetItem()
            cable_id = circuit.get("id", "")
            if cable_id in self.overridden_fields and "cable" in self.overridden_fields[cable_id]:
                cable_status.setText("手动")
                cable_status.setBackground(QColor(255, 255, 200))
            else:
                cable_status.setText("自动")
                cable_status.setBackground(QColor(200, 255, 200))
            self.setItem(i, 8, cable_status)

            # 计算电流(A)
            calc_current = circuit.get("breaker_current", 0.0)
            self.setItem(i, 9, QTableWidgetItem(str(round(calc_current, 2)) if calc_current else "-"))

            # 断路器校验
            brk_ver = circuit.get("verification_result", {}).get("breaker", {})
            verification = brk_ver.get("verification", {})
            brk_passed = all(verification.get(step, {}).get("passed", False) for step in ["step1_In", "step2_Icu", "step3_sensitivity"])
            brk_item = QTableWidgetItem("通过" if brk_passed else "未通过")
            if not brk_passed:
                brk_item.setBackground(QColor(255, 200, 200))
            self.setItem(i, 10, brk_item)

            # 电缆校验
            cbl_ver = circuit.get("verification_result", {}).get("cable", {})
            verification = cbl_ver.get("verification", {})
            cbl_passed = all(verification.get(c, {}).get("passed", False) for c in ["constraint1_ampacity", "constraint2_voltage"])
            cbl_item = QTableWidgetItem("通过" if cbl_passed else "未通过")
            if not cbl_passed:
                cbl_item.setBackground(QColor(255, 200, 200))
            self.setItem(i, 11, cbl_item)

            # 备注
            desc = circuit.get("description", "")
            self.setItem(i, 12, QTableWidgetItem(desc))

            # 备用回路灰色显示
            if circuit.get("type") == "reference" or circuit.get("category") == "spare":
                for j in range(13):
                    item = self.item(i, j)
                    if item:
                        item.setBackground(QColor(240, 240, 240))

        self.blockSignals(False)
        self._is_loading = False

    def add_circuit(self, category: str = "lighting"):
        """添加回路"""
        # 确定回路ID
        existing_ids = [c.get("id", "") for c in self.circuits if c.get("type") != "reference"]

        prefix_map = {
            "lighting_normal": "L",
            "lighting_emergency": "E",
            "socket_normal": "S",
            "socket_fire": "FS",
            "power_normal": "P",
            "power_fire": "FP",
            "lighting": "L",
            "socket": "S",
            "power": "P",
            "spare": "B"
        }
        prefix = prefix_map.get(category, "L")

        num = 1
        while f"{prefix}{num}" in existing_ids:
            num += 1
        circuit_id = f"{prefix}{num}"

        # 自动分配相位
        used_phases = [c.get("phase", "L1") for c in self.circuits if c.get("type") != "reference"]
        phase = "L1"
        if category != "power" and category != "power_normal":
            l1_count = used_phases.count("L1")
            l2_count = used_phases.count("L2")
            l3_count = used_phases.count("L3")
            if l2_count <= l1_count and l2_count <= l3_count:
                phase = "L2"
            elif l3_count <= l1_count:
                phase = "L3"
            else:
                phase = "L1"
        else:
            phase = "3P"

        # 默认负荷
        cat_data = None
        cats = library_loader.load_categories()
        if cats:
            for group in cats.get("categories", {}).values():
                for cat in group.values():
                    if cat.get("id") == category:
                        cat_data = cat
                    elif category in ["lighting", "socket", "power", "spare"]:
                        if cat.get("id", "").startswith(category):
                            cat_data = cat

        default_load = cat_data.get("default_load", 1.0) if cat_data else 1.0

        # 新增回路
        new_circuit = {
            "id": circuit_id,
            "type": "circuit",
            "load": default_load,
            "category": category if category in ["lighting", "socket", "power"] else "lighting",
            "phase": phase,
            "breaker_model": "",
            "cable": "",
            "description": ""
        }

        # 自动计算和选型
        self._auto_calculate_single(new_circuit)

        self.circuits.append(new_circuit)
        self._refresh_table()
        self.data_changed.emit()

    def add_reference(self):
        """添加引用回路"""
        if not hasattr(self, 'available_systems') or not self.available_systems:
            QMessageBox.information(self, "提示", "没有可用的下级配电箱")
            return

        # 创建对话框
        dialog = ReferenceSelectionDialog(self.available_systems, self.panel_data.get('id', ''), self)
        if dialog.exec() == QDialog.Accepted:
            selected = dialog.get_selected_system()
            if selected:
                ref_id = selected.get('id', '')
                # 检查重复
                existing_refs = [c.get('ref_system', '') for c in self.circuit_table.circuits]
                if ref_id in existing_refs:
                    QMessageBox.warning(self, "提示", f"已经引用了 {ref_id}")
                    return

                # 创建引用回路
                ref_circuit = {
                    'id': f'R-{ref_id}',
                    'type': 'reference',
                    'ref_system': ref_id,
                    'ref_file': selected.get('file', '')
                }

                self.circuit_table.circuits.append(ref_circuit)
                self.circuit_table._refresh_table()
                self._update_inlet_summary()
                self._on_data_changed()
    def remove_current(self):
        """移除当前行"""
        current_row = self.currentRow()
        if current_row >= 0 and current_row < len(self.circuits):
            self.circuits.pop(current_row)
            self._refresh_table()
            self.data_changed.emit()

    def _on_type_changed(self, row: int):
        """类型改变"""
        if self._is_loading or row < 0 or row >= len(self.circuits):
            return

        circuit = self.circuits[row]
        if circuit.get("type") == "reference":
            return

        # 从下拉获取类型
        widget = self.cellWidget(row, 2)
        if widget and isinstance(widget, QComboBox):
            type_text = widget.currentText()

            # 映射回 category
            type_map = {
                "普通照明": "lighting",
                "应急照明": "lighting",
                "普通插座": "socket",
                "消防插座": "socket",
                "普通电力": "power",
                "消防电力": "power",
                "备用": "spare"
            }
            circuit["category"] = type_map.get(type_text, "lighting")

            # 更新 description 标记
            if type_text == "应急照明":
                circuit["description"] = "emergency " + circuit.get("description", "")
            elif type_text == "消防插座":
                circuit["description"] = "fire " + circuit.get("description", "")
            elif type_text == "消防电力":
                circuit["description"] = "fire " + circuit.get("description", "")

            # 重新自动计算
            circuit["breaker_model"] = ""
            circuit["cable"] = ""
            self._auto_calculate_single(circuit)

        self.data_changed.emit()

    def _on_load_changed(self, row: int):
        """负荷改变"""
        if self._is_loading or row < 0 or row >= len(self.circuits):
            return

        circuit = self.circuits[row]
        if circuit.get("type") == "reference":
            return

        # 获取新的负荷值
        widget = self.cellWidget(row, 3)
        if widget and isinstance(widget, QDoubleSpinBox):
            circuit["load"] = widget.value()

        # 自动计算
        self._auto_calculate_single(circuit)
        self.data_changed.emit()

    def _on_phase_changed(self, row: int):
        """相位改变"""
        if self._is_loading or row < 0 or row >= len(self.circuits):
            return

        circuit = self.circuits[row]
        widget = self.cellWidget(row, 4)
        if widget and isinstance(widget, QComboBox):
            circuit["phase"] = widget.currentText()

        self.data_changed.emit()

    def _on_breaker_changed(self, row: int):
        """断路器改变"""
        if self._is_loading or row < 0 or row >= len(self.circuits):
            return

        circuit = self.circuits[row]
        widget = self.cellWidget(row, 5)
        if widget and isinstance(widget, QComboBox):
            circuit["breaker_model"] = widget.currentText()

        # 重新选电缆
        self._auto_select_cable_for_breaker(circuit)
        self.data_changed.emit()

    def _on_cable_changed(self, row: int):
        """电缆改变"""
        if self._is_loading or row < 0 or row >= len(self.circuits):
            return

        circuit = self.circuits[row]
        widget = self.cellWidget(row, 6)
        if widget and isinstance(widget, QComboBox):
            circuit["cable"] = widget.currentText()

        self.data_changed.emit()

    def _on_cell_changed(self, row: int, col: int):
        """单元格改变"""
        if row < 0 or row >= len(self.circuits):
            return

        circuit = self.circuits[row]

        # 更新备注
        if col == 7:
            item = self.item(row, col)
            if item:
                circuit["description"] = item.text()

        # 更新回路ID
        elif col == 1:
            item = self.item(row, col)
            if item:
                circuit["id"] = item.text()

        self.data_changed.emit()

    def _auto_calculate_single(self, circuit: Dict[str, Any]):
        """自动计算单个回路，包含校验"""
        if circuit.get("type") == "reference":
            return

        # 加载 calc_config
        calc_config = {}
        if self.project_path:
            calc_config_path = os.path.join(self.project_path, "..", "configs", "calc_default.json")
            calc_config_path = os.path.abspath(calc_config_path)
            try:
                with open(calc_config_path, 'r', encoding='utf-8') as f:
                    calc_config = json.load(f)
            except:
                pass

        # 获取分类配置
        category = circuit.get("category", "lighting")
        cats = library_loader.load_categories()
        cat_config = None
        if cats:
            for group in cats.get("categories", {}).values():
                for cat in group.values():
                    if category in cat.get("id", ""):
                        cat_config = cat
                        break

        if not cat_config:
            cat_config = {
                "demand_factor_default": 0.8,
                "power_factor_default": 0.9,
                "voltage": 220
            }

        # 计算电流
        load = circuit.get("load", 1.0)
        df = cat_config.get("demand_factor_default", 0.8)
        pf = cat_config.get("power_factor_default", 0.9)
        voltage = cat_config.get("voltage", 220)

        if voltage >= 380:
            breaker_current = (load * df * 1000) / (1.732 * voltage * pf)
        else:
            breaker_current = (load * df * 1000) / (voltage * pf)

        circuit["breaker_current"] = breaker_current

        # 自动选型（带校验）
        if not circuit.get("breaker_model"):
            breaker = library_loader.select_breaker_with_verification(breaker_current, calc_config, cat_config)
            if breaker:
                circuit["breaker_model"] = breaker.get("model", "")
                circuit["breaker_In"] = breaker.get("In", 0)
                circuit.setdefault("verification_result", {})["breaker"] = breaker

        # 自动选电缆（带校验）
        self._auto_select_cable_for_breaker(circuit, calc_config)

    def _auto_select_cable_for_breaker(self, circuit: Dict[str, Any], calc_config: dict = None):
        """根据断路器选电缆（带校验）"""
        if circuit.get("type") == "reference":
            return

        if circuit.get("cable"):
            # 已经手动选了，不变
            return

        breaker_model = circuit.get("breaker_model", "")
        if not breaker_model:
            return

        breaker = library_loader.get_breaker_by_model(breaker_model)
        if not breaker:
            return

        breaker_in = breaker.get("In", 0)
        Ic = circuit.get("breaker_current", 0.0)

        # 获取分类配置
        category = circuit.get("category", "lighting")
        cats = library_loader.load_categories()
        cat_config = {}
        if cats:
            for group in cats.get("categories", {}).values():
                for cat in group.values():
                    if category in cat.get("id", ""):
                        cat_config = cat
                        break

        voltage = cat_config.get("voltage", 220)
        pf = cat_config.get("power_factor_default", 0.9)
        cable_length_m = 20.0  # 默认电缆长度

        if not calc_config:
            calc_config = {}

        cable = library_loader.select_cable_with_verification(
            breaker_in, Ic, cable_length_m, voltage, pf, cat_config, calc_config
        )
        if cable:
            circuit["cable"] = cable.get("model", "")
            circuit.setdefault("verification_result", {})["cable"] = cable



    def _reset_breaker_to_auto(self, row: int):
        """"重置断路器为自动选型"""
        if row < 0 or row >= len(self.circuits):
            return
        circuit = self.circuits[row]
        if circuit.get("type") == "reference":
            return
        # 清除覆盖
        circuit_id = circuit.get("id", "")
        if circuit_id in self.overridden_fields:
            if "breaker_model" in self.overridden_fields[circuit_id]:
                del self.overridden_fields[circuit_id]["breaker_model"]
            if not self.overridden_fields[circuit_id]:
                del self.overridden_fields[circuit_id]
        # 清除手动选型，重新自动计算
        circuit["breaker_model"] = ""
        self._auto_calculate_single(circuit)
        self._refresh_table()
        self.data_changed.emit()

    def _reset_cable_to_auto(self, row: int):
        """"重置电缆为自动选型"""
        if row < 0 or row >= len(self.circuits):
            return
        circuit = self.circuits[row]
        if circuit.get("type") == "reference":
            return
        # 清除覆盖
        circuit_id = circuit.get("id", "")
        if circuit_id in self.overridden_fields:
            if "cable" in self.overridden_fields[circuit_id]:
                del self.overridden_fields[circuit_id]["cable"]
            if not self.overridden_fields[circuit_id]:
                del self.overridden_fields[circuit_id]
        # 清除手动选型，重新自动计算
        circuit["cable"] = ""
        self._auto_calculate_single(circuit)
        self._refresh_table()
        self.data_changed.emit()
class ReferenceSelectionDialog(QDialog):
    """"对话框：选择要引用的下级配电箱"""
    def __init__(self, available_systems: list, current_panel_id: str, parent=None):
        super().__init__(parent)
        self.available_systems = available_systems
        self.current_panel_id = current_panel_id
        self.selected_system = None
        self._init_ui()

    def _init_ui(self):
        self.setWindowTitle("引用下级配电箱")
        self.setMinimumSize(400, 300)
        
        layout = QVBoxLayout(self)
        
        # 信息标签
        info_label = QLabel(f"当前配电箱: {self.current_panel_id}\n请选择要引用的下级配电箱：")
        layout.addWidget(info_label)
        
        # 系统列表
        self.system_list = QListWidget()
        for system in self.available_systems:
            system_id = system.get("id", "")
            # 过滤自引用
            if system_id == self.current_panel_id:
                continue
            item_text = f"{system_id}"
            self.system_list.addItem(item_text)
        
        self.system_list.itemClicked.connect(self._on_system_selected)
        layout.addWidget(self.system_list)
        
        # 按钮
        button_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)
        layout.addWidget(button_box)

    def _on_system_selected(self, item):
        """系统选中"""
        system_id = item.text()
        for system in self.available_systems:
            if system.get("id") == system_id:
                self.selected_system = system
                break

    def get_selected_system(self) -> dict:
        """获取选中的系统"""
        return self.selected_system


class PanelEditor(QWidget):
    """配电箱编辑器"""

    def __init__(self, parent=None):
        super().__init__(parent)

        self.project_path: Optional[str] = None
        self.panel_data: Optional[Dict[str, Any]] = None
        self.system_file: Optional[str] = None
        self.available_systems: list = []

        self._init_ui()

    def _init_ui(self):
        """初始化 UI"""
        layout = QVBoxLayout(self)

        # 进线概览
        inlet_group = QGroupBox("进线概览")
        inlet_layout = QHBoxLayout()

        self.total_load_label = QLabel("总负荷: 0.0 kW")
        self.inlet_current_label = QLabel("进线电流: 0.0 A")
        self.inlet_breaker_combo = QComboBox()
        self.inlet_breaker_combo.setMinimumWidth(180)
        self.inlet_cable_combo = QComboBox()
        self.inlet_cable_combo.setMinimumWidth(180)

        inlet_layout.addWidget(self.total_load_label)
        inlet_layout.addWidget(self.inlet_current_label)
        inlet_layout.addWidget(QLabel("进线开关:"))
        inlet_layout.addWidget(self.inlet_breaker_combo)
        inlet_layout.addWidget(QLabel("进线电缆:"))
        inlet_layout.addWidget(self.inlet_cable_combo)
        inlet_layout.addStretch()

        inlet_group.setLayout(inlet_layout)
        layout.addWidget(inlet_group)

        # 分割线
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setFrameShadow(QFrame.Sunken)
        layout.addWidget(line)

        # 回路表格
        self.circuit_table = CircuitTable()
        self.circuit_table.data_changed.connect(self._on_data_changed)
        layout.addWidget(self.circuit_table)

        # 按钮栏
        btn_layout = QHBoxLayout()

        btn_add_lighting = QPushButton("+ 添加照明")
        btn_add_lighting.clicked.connect(lambda: self._add_circuit("lighting_normal"))
        btn_layout.addWidget(btn_add_lighting)

        btn_add_socket = QPushButton("+ 添加插座")
        btn_add_socket.clicked.connect(lambda: self._add_circuit("socket_normal"))
        btn_layout.addWidget(btn_add_socket)

        btn_add_power = QPushButton("+ 添加电力")
        btn_add_power.clicked.connect(lambda: self._add_circuit("power_normal"))
        btn_layout.addWidget(btn_add_power)

        btn_add_spare = QPushButton("+ 添加备用")
        btn_add_spare.clicked.connect(lambda: self._add_circuit("spare"))
        btn_layout.addWidget(btn_add_spare)

        btn_add_ref = QPushButton("+ 引用下级")
        btn_add_ref.clicked.connect(self._add_reference)
        btn_layout.addWidget(btn_add_ref)

        btn_remove = QPushButton("- 移除")
        btn_remove.clicked.connect(self._remove_circuit)
        btn_layout.addWidget(btn_remove)

        btn_layout.addStretch()

        layout.addLayout(btn_layout)

        # 底工具栏
        bottom_layout = QHBoxLayout()
        bottom_layout.addStretch()

        self.btn_recalc = QPushButton("🔄 重新计算")
        self.btn_recalc.clicked.connect(self._recalculate)
        bottom_layout.addWidget(self.btn_recalc)

        self.btn_save = QPushButton("💾 保存")
        self.btn_save.clicked.connect(self._save)
        bottom_layout.addWidget(self.btn_save)

        layout.addLayout(bottom_layout)

    def load_panel(self, project_path: str, system_data: Dict[str, Any], available_systems: list = None):
        self.available_systems = available_systems or []
        """加载配电箱"""
        self.project_path = project_path
        self.system_file = system_data.get("file", "")

        # 读取 panel json
        panel_file = os.path.join(project_path, self.system_file) if self.system_file else None

        if panel_file and os.path.exists(panel_file):
            try:
                with open(panel_file, "r", encoding="utf-8") as f:
                    self.panel_data = json.load(f)
            except Exception as e:
                QMessageBox.warning(self, "错误", f"读取失败：{str(e)}")
                return

        if not self.panel_data:
            self.panel_data = {
                "id": system_data.get("id", "Unknown"),
                "type": "panel",
                "children": []
            }

        # 加载参数覆盖
        from src.data_loader import load_parameter_overrides
        panel_id = self.panel_data.get("id", system_data.get("id", ""))
        self.overrides_data = load_parameter_overrides(panel_id, project_path)

        # 加载回路到表格
        children = self.panel_data.get("children", [])
        self.circuit_table.load_circuits(project_path, children, self.overrides_data)
        self.circuit_table.available_systems = self.available_systems
        self.circuit_table.panel_data = self.panel_data
        self._update_inlet_summary()
        self._on_data_changed()


    def _add_circuit(self, category: str):
        """添加回路"""
        self.circuit_table.available_systems = self.available_systems
        self.circuit_table.panel_data = self.panel_data
        self.circuit_table.add_circuit(category)

    def _add_reference(self):
        """添加引用"""
        self.circuit_table.available_systems = self.available_systems
        self.circuit_table.panel_data = self.panel_data
        self.circuit_table.add_reference()

    def _remove_circuit(self):
        """移除回路"""
        self.circuit_table.remove_current()

    def _recalculate(self, silent=False):
        """重新计算"""
        if not self.panel_data:
            return
        import dataclasses
        from enum import Enum
        from src.load_calculator import calculate_loads
        from src.model_builder import ModelBuilder
        from src import data_loader

        calc_config = data_loader.load_config(
            os.path.join(os.path.dirname(__file__), "..", "configs", "calc_default.json")
        )
        overrides = data_loader.load_parameter_overrides(
            self.panel_data.get("id", ""), self.project_path
        )
        model = ModelBuilder.from_json(self.panel_data, self.project_path)
        calculate_loads(model, calc_config, overrides)

        # 将 model 转回 dict，并递归转换枚举为值
        def convert(obj):
            if isinstance(obj, Enum):
                return obj.value
            if isinstance(obj, dict):
                return {k: convert(v) for k, v in obj.items()}
            if isinstance(obj, list):
                return [convert(i) for i in obj]
            return obj

        self.panel_data = convert(dataclasses.asdict(model))
        self.circuit_table.load_circuits(self.project_path, self.panel_data.get("children", []), overrides)
        self._update_inlet_summary()
        if not silent:
            QMessageBox.information(self, "完成", "重新计算完成")

    def _save(self):
        """保存"""
        if not self.panel_data or not self.system_file:
            return
        import json
        panel_file = os.path.join(self.project_path, self.system_file)
        try:
            with open(panel_file, "w", encoding="utf-8") as f:
                json.dump(self.panel_data, f, indent=2, ensure_ascii=False)
            QMessageBox.information(self, "成功", "保存成功！")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"保存失败：{str(e)}")

    def _on_data_changed(self):
        """数据变化"""
        if self.panel_data:
            self.panel_data["children"] = self.circuit_table.get_circuits()
            self._recalculate(silent=True)

    def _update_inlet_summary(self):
        """更新进线概览"""
        if not self.panel_data:
            return
        calculated = self.panel_data.get("_calculated", {})
        total_load = calculated.get("total_load_kw", 0.0)
        incomer_current = calculated.get("incomer_current_a", 0.0)
        self.total_load_label.setText(f"总负荷: {total_load} kW")
        self.inlet_current_label.setText(f"进线电流: {incomer_current} A")

        # 更新进线开关下拉框
        self.inlet_breaker_combo.blockSignals(True)
        self.inlet_breaker_combo.clear()
        self.inlet_breaker_combo.addItems(library_loader.get_all_breaker_models())
        incomer_breaker = calculated.get("incomer_breaker", "")
        if incomer_breaker:
            index = self.inlet_breaker_combo.findText(incomer_breaker)
            if index >= 0:
                self.inlet_breaker_combo.setCurrentIndex(index)
        self.inlet_breaker_combo.blockSignals(False)

        # 更新进线电缆下拉框
        self.inlet_cable_combo.blockSignals(True)
        self.inlet_cable_combo.clear()
        self.inlet_cable_combo.addItems(library_loader.get_all_cable_models())
        incomer_cable = calculated.get("incomer_cable", "")
        if incomer_cable:
            index = self.inlet_cable_combo.findText(incomer_cable)
            if index >= 0:
                self.inlet_cable_combo.setCurrentIndex(index)
        self.inlet_cable_combo.blockSignals(False)
