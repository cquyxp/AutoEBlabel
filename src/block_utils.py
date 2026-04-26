from typing import Dict, Any, List


def extract_blocks_from_config(config: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    从 FM 配置文件中提取所有块定义
    返回去重后的块清单
    """
    blocks = {}

    # 1. 提取主配置块
    main_blocks = [
        ("panel_block", "panel_width", "panel_height", "panel_description", "panel_insertion_point"),
        ("circuit_block", "circuit_width", "circuit_height", "circuit_description", "circuit_insertion_point"),
        ("reference_block", "reference_width", "reference_height", "reference_description", "reference_insertion_point"),
        ("fallback_block", "fallback_width", "fallback_height", "fallback_description", "fallback_insertion_point"),
    ]

    for block_key, w_key, h_key, desc_key, ip_key in main_blocks:
        if block_key in config:
            block_name = config[block_key]
            if block_name and block_name not in blocks:
                blocks[block_name] = {
                    "name": block_name,
                    "description": config.get(desc_key, ""),
                    "width": config.get(w_key, 0),
                    "height": config.get(h_key, 0),
                    "insertion_point": config.get(ip_key, [0, 0])
                }

    # 2. 提取 block_mapping 中的所有值
    for key, block_name in config.get("block_mapping", {}).items():
        if block_name and block_name not in blocks:
            blocks[block_name] = {
                "name": block_name,
                "description": f"映射自: {key}",
                "width": 0,
                "height": 0,
                "insertion_point": [0, 0]
            }

    # 3. 提取 component_defaults 中的所有键
    for block_name, defaults in config.get("component_defaults", {}).items():
        if block_name not in blocks:
            blocks[block_name] = {
                "name": block_name,
                "description": defaults.get("description", ""),
                "width": defaults.get("width", 0),
                "height": defaults.get("height", 0),
                "insertion_point": defaults.get("insertion_point", [0, 0])
            }
        else:
            # 更新已有块的信息
            if defaults.get("description"):
                blocks[block_name]["description"] = defaults["description"]
            if defaults.get("width"):
                blocks[block_name]["width"] = defaults["width"]
            if defaults.get("height"):
                blocks[block_name]["height"] = defaults["height"]
            if defaults.get("insertion_point"):
                blocks[block_name]["insertion_point"] = defaults["insertion_point"]

    return list(blocks.values())


def extract_required_blocks(config: Dict[str, Any]) -> List[Dict[str, Any]]:
    """orchestrator 使用的别名"""
    return extract_blocks_from_config(config)
