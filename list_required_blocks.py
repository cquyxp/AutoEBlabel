#!/usr/bin/env python3
"""
输出系统所需的所有块定义名称清单
"""
import json
import argparse
import os
import sys

# 确保项目根目录在 sys.path 中，以便导入 src 模块
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from typing import Dict, Any, List

from src.block_utils import extract_blocks_from_config


def print_blocks_console(blocks: List[Dict[str, Any]]):
    """格式化输出到控制台"""
    print("=" * 80)
    print("Required block definitions for AutoEBlabel")
    print("=" * 80)
    print()

    for block in sorted(blocks, key=lambda x: x["name"]):
        name = block["name"]
        desc = block["description"] or "（无说明）"
        width = block["width"]
        height = block["height"]
        ip = block["insertion_point"]

        line = f"- {name:<20}  ({desc})"
        if width and height:
            line += f"  width={width}, height={height}"
        if ip:
            line += f", 建议插入基点: ({ip[0]},{ip[1]})"
        print(line)

    print()
    print("=" * 80)
    print("请根据以上清单在 AutoCAD 中创建对应块定义，并确保名称完全一致。")
    print("=" * 80)


def write_blocks_file(blocks: List[Dict[str, Any]], output_path: str):
    """输出到 JSON 文件"""
    output = {
        "version": "1.0",
        "description": "AutoEBlabel required block definitions",
        "blocks": blocks
    }
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(output, f, indent=2, ensure_ascii=False)
    print(f"✓ 块清单已写入: {output_path}")


def main():
    parser = argparse.ArgumentParser(
        description="输出 AutoEBlabel 所需的块定义清单"
    )
    parser.add_argument(
        "--config",
        default="configs/fm_default.json",
        help="FM 配置文件路径 (默认: configs/fm_default.json)"
    )
    parser.add_argument(
        "--output",
        help="输出到 JSON 文件（可选）"
    )

    args = parser.parse_args()

    # 加载配置
    config_path = args.config
    if not os.path.isabs(config_path):
        config_path = os.path.join(os.path.dirname(__file__), config_path)

    if not os.path.exists(config_path):
        print(f"✗ 配置文件不存在: {config_path}")
        return 1

    with open(config_path, 'r', encoding='utf-8') as f:
        config = json.load(f)

    # 提取块
    blocks = extract_blocks_from_config(config)

    # 输出
    print_blocks_console(blocks)

    if args.output:
        output_path = args.output
        if not os.path.isabs(output_path):
            output_path = os.path.join(os.path.dirname(__file__), output_path)
        write_blocks_file(blocks, output_path)

    return 0


if __name__ == "__main__":
    sys.exit(main())
