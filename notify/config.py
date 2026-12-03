"""通知配置文件加载与校验。

配置文件路径优先级：
  1. 环境变量 WORKBUDDY_NOTIFY_CONFIG
  2. 脚本同目录的 notify_config.json
"""

import json
import os


def _config_path():
    """返回配置文件路径；不存在时返回 None。"""
    override = os.environ.get("WORKBUDDY_NOTIFY_CONFIG")
    if override:
        return override if os.path.isfile(override) else None
    default = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "notify_config.json",
    )
    return default if os.path.isfile(default) else None


def load_config():
    """加载通知配置；文件不存在或格式错误时返回空配置（不抛异常）。"""
    path = _config_path()
    if not path:
        return {"channels": {}}

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {"channels": {}}

    if not isinstance(data, dict):
        return {"channels": {}}

    channels = data.get("channels")
    if not isinstance(channels, dict):
        channels = {}

    # 校验每个渠道的 enabled 字段类型
    for name, cfg in channels.items():
        if not isinstance(cfg, dict):
            channels[name] = {"enabled": False}
        elif "enabled" not in cfg:
            cfg["enabled"] = False

    return {"channels": channels}


def get_enabled_channels(config):
    """返回已启用的渠道名列表。"""
    channels = config.get("channels") or {}
    return [name for name, cfg in channels.items()
            if isinstance(cfg, dict) and cfg.get("enabled") is True]
