#!/usr/bin/env python3
"""
运行示例项目
"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.orchestrator import run_generation


def main():
    project_path = os.path.join(os.path.dirname(__file__), "examples", "sample_project")
    output_dir = os.path.join(project_path, "output")

    print("=" * 50)
    print("AutoEBlabel - 电气系统图生成引擎")
    print("=" * 50)
    print(f"项目路径: {project_path}")
    print(f"输出目录: {output_dir}")
    print()

    success = run_generation(project_path, output_dir)

    print()
    if success:
        print("✓ 生成成功！")
        print(f"请查看 {output_dir} 目录下的 DXF 文件")
    else:
        print("✗ 生成失败！")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
