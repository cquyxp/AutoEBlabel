"""
AutoEBlabel 主窗口
"""
import os
import json
import sys
from pathlib import Path
from typing import Optional, Dict, Any
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
    QTreeWidget, QTreeWidgetItem, QSplitter, QToolBar,
    QStatusBar, QMessageBox, QFileDialog, QPushButton, QLabel,
    QDialog, QFormLayout, QLineEdit, QDialogButtonBox
)
from PySide6.QtCore import Qt, Slot, Signal
from PySide6.QtGui import QAction, QIcon

from ui.panel_editor import PanelEditor
from ui.library_manager import LibraryManagerDialog


class MainWindow(QMainWindow):
    """AutoEBlabel 主窗口"""

    def __init__(self):
        super().__init__()
        self.project_path: Optional[str] = None
        self.project_data: Optional[Dict[str, Any]] = None
        self.current_panel: Optional[str] = None

        self._init_ui()
        self._init_menu()

    def _init_ui(self):
        """初始化 UI"""
        self.setWindowTitle("AutoEBlabel - 电气系统图生成引擎")
        self.setMinimumSize(1200, 800)

        # 中央部件
        central = QWidget()
        self.setCentralWidget(central)

        # 主布局（水平分割）
        main_layout = QHBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)

        # 分割器
        splitter = QSplitter(Qt.Horizontal)
        main_layout.addWidget(splitter)

        # 左侧：项目树
        self.project_tree = QTreeWidget()
        self.project_tree.setHeaderLabel("项目结构")
        self.project_tree.setFixedWidth(280)
        self.project_tree.itemClicked.connect(self._on_item_clicked)
        splitter.addWidget(self.project_tree)

        # 中间：配电箱编辑器
        self.panel_editor = PanelEditor()
        splitter.addWidget(self.panel_editor)

        # 设置分割比例
        splitter.setSizes([280, 920])

        # 状态栏
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("就绪 - 请打开项目")

    def _init_menu(self):
        """初始化菜单栏和工具栏"""
        menubar = self.menuBar()

        # 文件菜单
        file_menu = menubar.addMenu("文件(&F)")

        new_action = QAction("新建项目(&N)", self)
        new_action.triggered.connect(self._new_project)
        new_action.setShortcut("Ctrl+N")
        file_menu.addAction(new_action)

        open_action = QAction("打开项目(&O)", self)
        open_action.triggered.connect(self._open_project)
        open_action.setShortcut("Ctrl+O")
        file_menu.addAction(open_action)

        file_menu.addSeparator()

        exit_action = QAction("退出(&X)", self)
        exit_action.triggered.connect(self.close)
        exit_action.setShortcut("Ctrl+Q")
        file_menu.addAction(exit_action)

        # 工具栏
        toolbar = QToolBar("主工具栏")
        toolbar.setMovable(False)
        self.addToolBar(toolbar)

        toolbar.addAction(new_action)
        toolbar.addAction(open_action)
        toolbar.addSeparator()

        self.add_panel_action = QAction("➕ 添加配电箱", self)
        self.add_panel_action.triggered.connect(self._add_panel)
        self.add_panel_action.setEnabled(False)
        toolbar.addAction(self.add_panel_action)

        # 库管理菜单
        lib_menu = menubar.addMenu("库管理(&L)")

        breaker_lib_action = QAction("断路器库(&B)", self)
        breaker_lib_action.triggered.connect(self._open_breaker_lib)
        lib_menu.addAction(breaker_lib_action)

        cable_lib_action = QAction("电缆库(&C)", self)
        cable_lib_action.triggered.connect(self._open_cable_lib)
        lib_menu.addAction(cable_lib_action)

        # 工具菜单
        tools_menu = menubar.addMenu("工具(&T)")

        gen_all_action = QAction("生成全部(&G)", self)
        gen_all_action.triggered.connect(self._generate_all)
        gen_all_action.setShortcut("F5")
        tools_menu.addAction(gen_all_action)

    @Slot()
    def _open_project(self):
        """打开项目"""
        initial_dir = str(Path.home())
        examples_dir = os.path.join(os.path.dirname(__file__), "..", "examples", "sample_project")
        if os.path.exists(examples_dir):
            initial_dir = examples_dir

        path = QFileDialog.getExistingDirectory(
            self, "选择项目文件夹", initial_dir,
            QFileDialog.ShowDirsOnly | QFileDialog.DontResolveSymlinks
        )

        if not path:
            return

        # 检查 project.json
        project_file = os.path.join(path, "project.json")
        if not os.path.exists(project_file):
            QMessageBox.warning(self, "错误", "未找到 project.json 文件！")
            return

        try:
            with open(project_file, "r", encoding="utf-8") as f:
                self.project_data = json.load(f)
        except Exception as e:
            QMessageBox.critical(self, "错误", f"读取项目文件失败：{str(e)}")
            return

        self.project_path = path
        self._refresh_project_tree()
        self.add_panel_action.setEnabled(True)
        self.status_bar.showMessage(f"已打开项目: {self.project_data.get('project_name', 'Unnamed')}")

    def _refresh_project_tree(self):
        """刷新项目树"""
        self.project_tree.clear()

        if not self.project_data:
            return

        # 根节点
        root_item = QTreeWidgetItem([self.project_data.get("project_name", "Unnamed")])
        self.project_tree.addTopLevelItem(root_item)
        root_item.setExpanded(True)

        # 配电箱子节点
        systems = self.project_data.get("systems", [])
        for system in systems:
            panel_item = QTreeWidgetItem([system.get("id", "")])
            panel_item.setData(0, Qt.UserRole, system)
            root_item.addChild(panel_item)

    @Slot(QTreeWidgetItem, int)
    def _on_item_clicked(self, item: QTreeWidgetItem, column: int):
        """项目树点击事件"""
        system_data = item.data(0, Qt.UserRole)
        if system_data:
            self.current_panel = system_data.get("id")
            self.panel_editor.load_panel(self.project_path, system_data)

    @Slot()
    def _generate_all(self):
        """生成全部"""
        if not self.project_path:
            QMessageBox.warning(self, "提示", "请先打开项目！")
            return

        self.status_bar.showMessage("正在生成...")

        try:
            from src.orchestrator import run_generation
            output_dir = os.path.join(self.project_path, "output")
            success = run_generation(self.project_path, output_dir)

            if success:
                QMessageBox.information(self, "完成", "生成成功！")
                self.status_bar.showMessage("生成完成！")
            else:
                QMessageBox.warning(self, "提示", "部分系统生成失败，请检查日志。")
                self.status_bar.showMessage("部分失败")

        except Exception as e:
            QMessageBox.critical(self, "错误", f"生成失败：{str(e)}")
            self.status_bar.showMessage("生成失败")

    @Slot()
    def _open_breaker_lib(self):
        """打开断路器库"""
        dialog = LibraryManagerDialog("breakers", self)
        dialog.exec()

    @Slot()
    def _open_cable_lib(self):
        """打开电缆库"""
        dialog = LibraryManagerDialog("cables", self)
        dialog.exec()

    @Slot()
    def _new_project(self):
        """新建项目"""
        dialog = NewProjectDialog(self)
        if dialog.exec() == QDialog.Accepted:
            project_info = dialog.get_project_info()
            project_path = dialog.get_project_path()

            if not project_path or not project_info:
                return

            try:
                self._create_project_structure(project_path, project_info)
                self.project_path = project_path

                project_file = os.path.join(project_path, "project.json")
                with open(project_file, "r", encoding="utf-8") as f:
                    self.project_data = json.load(f)

                self._refresh_project_tree()
                self.add_panel_action.setEnabled(True)
                self.status_bar.showMessage(f"已新建项目: {self.project_data.get('project_name', 'Unnamed')}")
                QMessageBox.information(self, "完成", f"项目已创建在：\n{project_path}")

            except Exception as e:
                QMessageBox.critical(self, "错误", f"创建项目失败：{str(e)}")

    def _create_project_structure(self, path: str, info: dict):
        """创建项目目录结构和初始文件"""
        os.makedirs(path, exist_ok=True)

        dirs = ["systems", "constraints", "parameter_overrides", "output"]
        for d in dirs:
            os.makedirs(os.path.join(path, d), exist_ok=True)

        project_file = os.path.join(path, "project.json")
        project_data = {
            "project_name": info.get("name", "未命名项目"),
            "version": info.get("version", "1.0"),
            "systems": []
        }
        with open(project_file, "w", encoding="utf-8") as f:
            json.dump(project_data, f, indent=2, ensure_ascii=False)

        constraints_file = os.path.join(path, "constraints", "overrides.json")
        constraints_data = {"version": "4.0", "constraints": {}, "orphaned": []}
        with open(constraints_file, "w", encoding="utf-8") as f:
            json.dump(constraints_data, f, indent=2, ensure_ascii=False)

    @Slot()
    def _add_panel(self):
        """添加配电箱"""
        if not self.project_path or not self.project_data:
            QMessageBox.warning(self, "提示", "请先打开或新建项目！")
            return

        dialog = AddPanelDialog(self)
        if dialog.exec() == QDialog.Accepted:
            panel_id = dialog.get_panel_id()
            if not panel_id:
                return

            # 检查编号是否已存在
            existing_ids = [s.get("id", "") for s in self.project_data.get("systems", [])]
            if panel_id in existing_ids:
                QMessageBox.warning(self, "提示", f"配电箱编号 {panel_id} 已存在！")
                return

            # 创建 system json 文件
            system_file = f"systems/panel_{panel_id}.json"
            system_path = os.path.join(self.project_path, system_file)
            system_data = {
                "id": panel_id,
                "type": "panel",
                "incomer": {"rating": 0},
                "children": []
            }
            with open(system_path, "w", encoding="utf-8") as f:
                json.dump(system_data, f, indent=2, ensure_ascii=False)

            # 更新 project.json
            self.project_data.setdefault("systems", []).append({
                "id": panel_id,
                "file": system_file
            })
            project_file = os.path.join(self.project_path, "project.json")
            with open(project_file, "w", encoding="utf-8") as f:
                json.dump(self.project_data, f, indent=2, ensure_ascii=False)

            self._refresh_project_tree()
            self.status_bar.showMessage(f"已添加配电箱: {panel_id}")

            # 自动选中新添加的配电箱
            root_item = self.project_tree.topLevelItem(0)
            if root_item:
                for i in range(root_item.childCount()):
                    child = root_item.child(i)
                    if child.text(0) == panel_id:
                        self.project_tree.setCurrentItem(child)
                        self._on_item_clicked(child, 0)
                        break


class AddPanelDialog(QDialog):
    """添加配电箱对话框"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._init_ui()

    def _init_ui(self):
        self.setWindowTitle("添加配电箱")
        self.setMinimumWidth(350)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.id_edit = QLineEdit()
        self.id_edit.setPlaceholderText("例如：AL-1")
        form.addRow("配电箱编号:", self.id_edit)

        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.id_edit.setFocus()

    def _on_accept(self):
        if not self.id_edit.text().strip():
            QMessageBox.warning(self, "提示", "请输入配电箱编号")
            return
        self.accept()

    def get_panel_id(self) -> str:
        return self.id_edit.text().strip()


class NewProjectDialog(QDialog):
    """新建项目对话框"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.project_path = ""
        self._init_ui()

    def _init_ui(self):
        self.setWindowTitle("新建项目")
        self.setMinimumWidth(400)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("输入项目名称")
        form.addRow("项目名称:", self.name_edit)

        self.version_edit = QLineEdit("1.0")
        form.addRow("版本:", self.version_edit)

        self.path_label = QLabel("未选择路径")
        self.path_button = QPushButton("选择路径...")
        self.path_button.clicked.connect(self._select_path)
        path_layout = QHBoxLayout()
        path_layout.addWidget(self.path_label)
        path_layout.addWidget(self.path_button)
        form.addRow("项目路径:", path_layout)

        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _select_path(self):
        path = QFileDialog.getExistingDirectory(self, "选择项目根目录")
        if path:
            self.project_path = path
            self.path_label.setText(path)

    def _on_accept(self):
        if not self.name_edit.text().strip():
            QMessageBox.warning(self, "提示", "请填写项目名称")
            return
        if not self.project_path:
            QMessageBox.warning(self, "提示", "请选择项目路径")
            return
        self.accept()

    def get_project_info(self) -> dict:
        return {
            "name": self.name_edit.text().strip(),
            "version": self.version_edit.text().strip()
        }

    def get_project_path(self) -> str:
        return self.project_path
