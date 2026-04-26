"""
库管理对话框 - 通用断路器和电缆库编辑器
"""
import json
import os
from typing import Dict, Any, List

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QTreeWidget, QTreeWidgetItem,
    QLabel, QLineEdit, QDoubleSpinBox, QSpinBox,
    QPushButton, QFormLayout, QDialogButtonBox, QMessageBox,
    QWidget, QGroupBox, QScrollArea
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont


BREAKER_FIELDS = [
    ("model", "型号", "str"),
    ("In", "额定电流 In(A)", "float"),
    ("Icu", "分断能力 Icu(kA)", "float"),
    ("Iop", "灵敏度 Iop(A)", "float"),
    ("description", "描述", "str"),
]

CABLE_FIELDS = [
    ("model", "型号", "str"),
    ("section", "截面(mm²)", "float"),
    ("cores", "芯数", "int"),
    ("ampacity", "载流量(A)", "float"),
    ("r_20", "20℃电阻(Ω/km)", "float"),
    ("x", "电抗(Ω/km)", "float"),
    ("description", "描述", "str"),
]


class LibraryManagerDialog(QDialog):
    """通用库管理对话框"""

    def __init__(self, library_type: str, parent=None):
        super().__init__(parent)
        self.library_type = library_type
        self.library_path = self._get_library_path()
        self.data = {}
        self.current_item = None
        self.field_widgets = {}
        self.is_dirty = False

        self._init_ui()
        self._load_data()
        self._populate_tree()

        type_name = "断路器" if library_type == "breakers" else "电缆"
        self.setWindowTitle(f"{type_name}库管理")
        self.setMinimumSize(900, 600)

    def _get_library_path(self) -> str:
        root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        return os.path.join(root_dir, "libraries", f"{self.library_type}.json")

    def _init_ui(self):
        layout = QVBoxLayout(self)

        main_hlayout = QHBoxLayout()

        # 左侧：树形视图
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(0, 0, 0, 0)

        tree_label = QLabel("库结构")
        tree_label.setFont(QFont("", 9, QFont.Bold))
        left_layout.addWidget(tree_label)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["分类 / 系列 / 型号"])
        self.tree.itemClicked.connect(self._on_tree_item_clicked)
        self.tree.setMinimumWidth(280)
        left_layout.addWidget(self.tree)

        # 左侧按钮
        btn_layout_left = QHBoxLayout()
        self.btn_add_model = QPushButton("+ 添加型号")
        self.btn_add_model.clicked.connect(self._add_model)
        self.btn_delete = QPushButton("- 删除")
        self.btn_delete.clicked.connect(self._delete_item)
        btn_layout_left.addWidget(self.btn_add_model)
        btn_layout_left.addWidget(self.btn_delete)
        btn_layout_left.addStretch()
        left_layout.addLayout(btn_layout_left)

        main_hlayout.addWidget(left_widget, 1)

        # 右侧：编辑区域
        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right_widget = QWidget()
        self.edit_layout = QVBoxLayout(right_widget)

        self.path_label = QLabel()
        self.path_label.setWordWrap(True)
        self.edit_layout.addWidget(self.path_label)

        form_group = QGroupBox("属性编辑")
        self.form_layout = QFormLayout(form_group)
        self._build_form()
        self.edit_layout.addWidget(form_group)

        self.edit_layout.addStretch()
        right_scroll.setWidget(right_widget)
        main_hlayout.addWidget(right_scroll, 2)

        layout.addLayout(main_hlayout)

        # 底部按钮
        button_box = QDialogButtonBox(
            QDialogButtonBox.Save | QDialogButtonBox.Cancel | QDialogButtonBox.Reset
        )
        button_box.accepted.connect(self._save)
        button_box.rejected.connect(self.reject)
        button_box.button(QDialogButtonBox.Reset).clicked.connect(self._reload)
        layout.addWidget(button_box)

        self._set_edit_enabled(False)

    def _build_form(self):
        while self.form_layout.rowCount() > 0:
            self.form_layout.removeRow(0)
        self.field_widgets.clear()

        fields = BREAKER_FIELDS if self.library_type == "breakers" else CABLE_FIELDS

        for field_name, label, field_type in fields:
            if field_type == "str":
                widget = QLineEdit()
                widget.textChanged.connect(self._on_field_changed)
            elif field_type == "float":
                widget = QDoubleSpinBox()
                widget.setRange(0, 99999)
                widget.setDecimals(3)
                widget.valueChanged.connect(self._on_field_changed)
            elif field_type == "int":
                widget = QSpinBox()
                widget.setRange(0, 9999)
                widget.valueChanged.connect(self._on_field_changed)
            else:
                widget = QLineEdit()

            self.field_widgets[field_name] = widget
            self.form_layout.addRow(label + ":", widget)

    def _load_data(self):
        try:
            with open(self.library_path, "r", encoding="utf-8") as f:
                self.data = json.load(f)
        except Exception as e:
            QMessageBox.critical(self, "错误", f"加载库文件失败：{str(e)}")
            self.data = {"version": "1.0", "description": "", "categories": {}}

    def _populate_tree(self):
        self.tree.clear()
        categories = self.data.get("categories", {})

        for cat_name, series_dict in categories.items():
            cat_item = QTreeWidgetItem([cat_name])
            cat_item.setData(0, Qt.UserRole, {"type": "category", "name": cat_name})
            self.tree.addTopLevelItem(cat_item)

            for series_name, models_dict in series_dict.items():
                series_item = QTreeWidgetItem([series_name])
                series_item.setData(0, Qt.UserRole, {
                    "type": "series",
                    "category": cat_name,
                    "name": series_name
                })
                cat_item.addChild(series_item)

                for model_name in models_dict.keys():
                    model_item = QTreeWidgetItem([model_name])
                    model_item.setData(0, Qt.UserRole, {
                        "type": "model",
                        "category": cat_name,
                        "series": series_name,
                        "name": model_name
                    })
                    series_item.addChild(model_item)

            cat_item.setExpanded(True)

    def _on_tree_item_clicked(self, item, column):
        self.current_item = item
        data = item.data(0, Qt.UserRole)

        if not data:
            self._set_edit_enabled(False)
            return

        item_type = data.get("type")

        if item_type == "model":
            self._set_edit_enabled(True)
            self._load_model_to_form(data)
            path = f"分类: {data['category']} → 系列: {data['series']} → 型号: {data['name']}"
            self.path_label.setText(path)
        else:
            self._set_edit_enabled(False)
            self.path_label.setText("请选择具体型号进行编辑")

    def _load_model_to_form(self, data):
        category = data["category"]
        series = data["series"]
        model_name = data["name"]

        model_data = self.data["categories"][category][series].get(model_name, {})
        fields = BREAKER_FIELDS if self.library_type == "breakers" else CABLE_FIELDS

        for field_name, _, field_type in fields:
            widget = self.field_widgets.get(field_name)
            if not widget:
                continue
            value = model_data.get(field_name)

            if field_type == "str":
                widget.blockSignals(True)
                widget.setText(str(value) if value is not None else "")
                widget.blockSignals(False)
            elif field_type == "float":
                widget.blockSignals(True)
                widget.setValue(float(value) if value is not None else 0.0)
                widget.blockSignals(False)
            elif field_type == "int":
                widget.blockSignals(True)
                widget.setValue(int(value) if value is not None else 0)
                widget.blockSignals(False)

    def _save_form_to_model(self):
        if not self.current_item:
            return

        data = self.current_item.data(0, Qt.UserRole)
        if data.get("type") != "model":
            return

        category = data["category"]
        series = data["series"]
        model_name = data["name"]

        if category not in self.data["categories"]:
            return
        if series not in self.data["categories"][category]:
            return

        model_data = self.data["categories"][category][series].get(model_name, {})
        fields = BREAKER_FIELDS if self.library_type == "breakers" else CABLE_FIELDS

        for field_name, _, field_type in fields:
            widget = self.field_widgets.get(field_name)
            if not widget:
                continue

            if field_type == "str":
                value = widget.text().strip()
                if value:
                    model_data[field_name] = value
            elif field_type == "float":
                value = widget.value()
                model_data[field_name] = value
            elif field_type == "int":
                value = widget.value()
                model_data[field_name] = value

    def _add_model(self):
        categories = self.data.get("categories", {})
        if not categories:
            QMessageBox.warning(self, "提示", "请先添加分类和系列")
            return

        cat_name = list(categories.keys())[0]
        series_name = list(categories[cat_name].keys())[0]

        models = categories[cat_name][series_name]
        i = 1
        if self.library_type == "breakers":
            new_name = f"C{i}"
            while new_name in models:
                i += 1
                new_name = f"C{i}"
        else:
            new_name = f"BV-3x{i}"
            while new_name in models:
                i += 1
                new_name = f"BV-3x{i}"

        if self.library_type == "breakers":
            models[new_name] = {
                "model": new_name,
                "In": 6,
                "Icu": 6,
                "Iop": 5,
                "description": "",
                "tags": []
            }
        else:
            models[new_name] = {
                "model": new_name,
                "section": 2.5,
                "cores": 3,
                "ampacity": 24,
                "r_20": 7.41,
                "x": 0.08,
                "description": "",
                "tags": []
            }

        self.is_dirty = True
        self._populate_tree()
        QMessageBox.information(self, "成功", f"已添加 {new_name}")

    def _delete_item(self):
        if not self.current_item:
            return

        data = self.current_item.data(0, Qt.UserRole)
        if not data:
            return

        item_type = data.get("type")

        if item_type == "model":
            reply = QMessageBox.question(
                self, "确认", f"确定删除型号 {data['name']}？",
                QMessageBox.Yes | QMessageBox.No
            )
            if reply == QMessageBox.Yes:
                category = data["category"]
                series = data["series"]
                del self.data["categories"][category][series][data["name"]]
                self.is_dirty = True
                self._populate_tree()
                self._set_edit_enabled(False)

        elif item_type == "series":
            reply = QMessageBox.question(
                self, "确认", f"确定删除系列 {data['name']} 及其所有型号？",
                QMessageBox.Yes | QMessageBox.No
            )
            if reply == QMessageBox.Yes:
                category = data["category"]
                del self.data["categories"][category][data["name"]]
                self.is_dirty = True
                self._populate_tree()

        elif item_type == "category":
            reply = QMessageBox.question(
                self, "确认", f"确定删除分类 {data['name']} 及其所有内容？",
                QMessageBox.Yes | QMessageBox.No
            )
            if reply == QMessageBox.Yes:
                del self.data["categories"][data["name"]]
                self.is_dirty = True
                self._populate_tree()

    def _set_edit_enabled(self, enabled):
        for widget in self.field_widgets.values():
            widget.setEnabled(enabled)
        self.btn_delete.setEnabled(enabled)

    def _on_field_changed(self):
        self.is_dirty = True

    def _save(self):
        self._save_form_to_model()

        try:
            with open(self.library_path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
            QMessageBox.information(self, "成功", "保存成功！")
            self.is_dirty = False
            self.accept()
        except Exception as e:
            QMessageBox.critical(self, "错误", f"保存失败：{str(e)}")

    def _reload(self):
        reply = QMessageBox.question(
            self, "确认", "重新加载将丢失未保存的修改，确定继续？",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            self._load_data()
            self._populate_tree()
            self.is_dirty = False
