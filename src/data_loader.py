"""
数据层 - 加载文件，不做计算
"""
import json
import os
import logging
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)


def load_project(project_path: str) -> Dict[str, Any]:
    """加载项目元信息"""
    project_file = os.path.join(project_path, "project.json")
    logger.debug(f"加载项目文件: {project_file}")
    try:
        with open(project_file, 'r', encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        logger.error(f"项目文件不存在: {project_file}")
        raise
    except json.JSONDecodeError as e:
        logger.error(f"项目文件 JSON 解析失败: {project_file}, 错误: {e}")
        raise
    except Exception as e:
        logger.error(f"加载项目文件失败: {project_file}, 错误: {e}")
        raise


def load_system(file_path: str) -> Dict[str, Any]:
    """加载单个配电箱系统"""
    logger.debug(f"加载系统文件: {file_path}")
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        logger.error(f"系统文件不存在: {file_path}")
        raise
    except json.JSONDecodeError as e:
        logger.error(f"系统文件 JSON 解析失败: {file_path}, 错误: {e}")
        raise
    except Exception as e:
        logger.error(f"加载系统文件失败: {file_path}, 错误: {e}")
        raise


def load_constraints(file_path: str) -> Dict[str, Any]:
    """加载布局约束"""
    if os.path.exists(file_path):
        logger.debug(f"加载约束文件: {file_path}")
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except json.JSONDecodeError as e:
            logger.warning(f"约束文件 JSON 解析失败，使用默认值: {file_path}, 错误: {e}")
            return {"version": "4.0", "constraints": {}, "orphaned": []}
        except Exception as e:
            logger.warning(f"加载约束文件失败，使用默认值: {file_path}, 错误: {e}")
            return {"version": "4.0", "constraints": {}, "orphaned": []}
    logger.debug(f"约束文件不存在，使用默认值: {file_path}")
    return {"version": "4.0", "constraints": {}, "orphaned": []}


def load_parameter_overrides(panel_id: str, project_path: str) -> Dict[str, Any]:
    """加载参数覆盖文件"""
    overrides_dir = os.path.join(project_path, "parameter_overrides")
    overrides_file = os.path.join(overrides_dir, f"overrides_{panel_id}.json")
    if os.path.exists(overrides_file):
        logger.debug(f"加载参数覆盖文件: {overrides_file}")
        try:
            with open(overrides_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except json.JSONDecodeError as e:
            logger.warning(f"参数覆盖文件 JSON 解析失败，使用默认值: {overrides_file}, 错误: {e}")
            return {"version": "4.0", "panel_id": panel_id, "overrides": {}, "auto_clean": True}
        except Exception as e:
            logger.warning(f"加载参数覆盖文件失败，使用默认值: {overrides_file}, 错误: {e}")
            return {"version": "4.0", "panel_id": panel_id, "overrides": {}, "auto_clean": True}
    logger.debug(f"参数覆盖文件不存在，使用默认值: {overrides_file}")
    return {"version": "4.0", "panel_id": panel_id, "overrides": {}, "auto_clean": True}


def save_parameter_overrides(panel_id: str, project_path: str, overrides_data: Dict[str, Any]) -> bool:
    """保存参数覆盖到 parameter_overrides/overrides_{panel_id}.json"""
    overrides_dir = os.path.join(project_path, "parameter_overrides")
    os.makedirs(overrides_dir, exist_ok=True)
    overrides_file = os.path.join(overrides_dir, f"overrides_{panel_id}.json")

    # 确保必需字段
    if "version" not in overrides_data:
        overrides_data["version"] = "4.0"
    if "panel_id" not in overrides_data:
        overrides_data["panel_id"] = panel_id
    if "overrides" not in overrides_data:
        overrides_data["overrides"] = {}
    if "auto_clean" not in overrides_data:
        overrides_data["auto_clean"] = True

    logger.debug(f"保存参数覆盖文件: {overrides_file}")
    try:
        with open(overrides_file, 'w', encoding='utf-8') as f:
            json.dump(overrides_data, f, indent=2, ensure_ascii=False)
        logger.info(f"参数覆盖已保存: {overrides_file}")
        return True
    except Exception as e:
        logger.error(f"保存参数覆盖失败: {overrides_file}, 错误: {e}")
        return False


def load_config(config_path: str) -> Dict[str, Any]:
    """加载配置文件"""
    if os.path.exists(config_path):
        logger.debug(f"加载配置文件: {config_path}")
        try:
            with open(config_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except json.JSONDecodeError as e:
            logger.warning(f"配置文件 JSON 解析失败，返回空配置: {config_path}, 错误: {e}")
            return {}
        except Exception as e:
            logger.warning(f"加载配置文件失败，返回空配置: {config_path}, 错误: {e}")
            return {}
    logger.debug(f"配置文件不存在，返回空配置: {config_path}")
    return {}
