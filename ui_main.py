#!/usr/bin/env python3
"""
AutoEBlabel UI 入口
"""
import sys
import os

# 确保能找到 src 模块
src_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src")
if src_dir not in sys.path:
    sys.path.insert(0, src_dir)


def main():
    """主函数"""
    try:
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import Qt
        from ui.main_window import MainWindow

        app = QApplication(sys.argv)
        app.setApplicationName("AutoEBlabel")
        app.setOrganizationName("AutoEBlabel")

        window = MainWindow()
        window.show()

        return app.exec()
    except ImportError as e:
        print(f"错误：未找到 PySide6！请先安装：")
        print("  pip install PySide6")
        return 1
    except Exception as e:
        print(f"启动失败：{e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
