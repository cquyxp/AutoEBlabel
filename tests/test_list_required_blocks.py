"""
测试块清单提取
"""
import pytest

from list_required_blocks import extract_blocks_from_config
from src.orchestrator import extract_required_blocks


def _make_fm_config():
    """返回与 configs/fm_default.json 一致的配置"""
    return {
        "panel_block": "PANEL_STANDARD",
        "panel_width": 200,
        "panel_height": 100,
        "panel_description": "配电箱/柜",
        "panel_insertion_point": [0, 0],
        "circuit_block": "CIRCUIT_STANDARD",
        "circuit_width": 80,
        "circuit_height": 40,
        "circuit_description": "回路（断路器+电缆）",
        "circuit_insertion_point": [0, 0],
        "reference_block": "REFERENCE_STANDARD",
        "reference_width": 100,
        "reference_height": 60,
        "reference_description": "引用其他配电箱",
        "reference_insertion_point": [0, 0],
        "fallback_block": "BLK_ERROR",
        "fallback_width": 50,
        "fallback_height": 50,
        "fallback_description": "错误占位符",
        "fallback_insertion_point": [0, 0],
        "block_mapping": {
            "lighting_mcb": "BLK_MCB_1P",
            "socket_rcbo": "BLK_RCBO_1P",
            "power_mccb": "BLK_MCCB_3P",
            "meter": "BLK_METER",
            "spd": "BLK_SPD",
        },
        "component_defaults": {
            "BLK_MCB_1P": {"width": 300, "height": 180, "description": "照明/插座单极断路器"},
            "BLK_RCBO_1P": {"width": 360, "height": 180, "description": "漏电保护开关"},
            "BLK_MCCB_3P": {"width": 450, "height": 220, "description": "塑壳断路器"},
            "BLK_METER": {"width": 320, "height": 200, "description": "电表"},
            "BLK_SPD": {"width": 280, "height": 160, "description": "浪涌保护器"},
        },
    }


class TestExtractBlocksFromConfig:

    def test_extracts_main_blocks(self):
        config = _make_fm_config()
        blocks = extract_blocks_from_config(config)
        names = [b["name"] for b in blocks]
        assert "PANEL_STANDARD" in names
        assert "CIRCUIT_STANDARD" in names
        assert "REFERENCE_STANDARD" in names
        assert "BLK_ERROR" in names

    def test_extracts_block_mapping(self):
        config = _make_fm_config()
        blocks = extract_blocks_from_config(config)
        names = [b["name"] for b in blocks]
        assert "BLK_MCB_1P" in names
        assert "BLK_RCBO_1P" in names
        assert "BLK_MCCB_3P" in names

    def test_block_has_required_fields(self):
        config = _make_fm_config()
        blocks = extract_blocks_from_config(config)
        for block in blocks:
            assert "name" in block
            assert "description" in block
            assert "width" in block
            assert "height" in block
            assert "insertion_point" in block

    def test_deduplication(self):
        """同名块不应重复出现"""
        config = _make_fm_config()
        blocks = extract_blocks_from_config(config)
        names = [b["name"] for b in blocks]
        assert len(names) == len(set(names))

    def test_empty_config_returns_empty(self):
        blocks = extract_blocks_from_config({})
        assert blocks == []


class TestExtractRequiredBlocks:

    def test_extracts_main_blocks(self):
        config = _make_fm_config()
        blocks = extract_required_blocks(config)
        names = [b["name"] for b in blocks]
        assert "PANEL_STANDARD" in names
        assert "CIRCUIT_STANDARD" in names

    def test_extracts_block_mapping(self):
        config = _make_fm_config()
        blocks = extract_required_blocks(config)
        names = [b["name"] for b in blocks]
        assert "BLK_MCB_1P" in names

    def test_empty_config_returns_empty(self):
        blocks = extract_required_blocks({})
        assert blocks == []

    def test_deduplication(self):
        config = _make_fm_config()
        blocks = extract_required_blocks(config)
        names = [b["name"] for b in blocks]
        assert len(names) == len(set(names))

    def test_returns_list(self):
        config = _make_fm_config()
        result = extract_required_blocks(config)
        assert isinstance(result, list)
