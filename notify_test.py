"""通知渠道连通性测试：一键发送测试消息到已配置的渠道。

用法：
  python notify_test.py          # 发送测试消息
  python notify_test.py --list  # 只列出已启用的渠道，不发送
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from notify.config import load_config, get_enabled_channels
from notify.channels import CHANNELS


SAMPLE_DATA = {
    "platform": "WorkBuddy",
    "timestamp": "2026-12-03T21:04:00+08:00",
    "trigger": "test",
    "summary": {
        "total_accounts": 2,
        "claimed_count": 1,
        "already_count": 1,
        "failed_count": 0,
        "total_credits_gained": 100,
    },
    "accounts": [
        {
            "name": "work",
            "uid": "a1b2c3d4…",
            "result": "CLAIMED",
            "success": True,
            "credits_gained": 100,
            "total_credits": 5000,
            "streak_days": 7,
            "credit": 100,
            "report": "成功领取 100 积分（连续 7 天，累计 5000 积分）",
            "credits_expiring": [],
        },
        {
            "name": "home",
            "uid": "e5f6g7h8…",
            "result": "ALREADY",
            "success": True,
            "credits_gained": 0,
            "total_credits": 3200,
            "streak_days": 16,
            "credit": None,
            "report": "今日已签过（今日 +100，连续 16 天，累计 3200 积分）",
            "credits_expiring": [],
        },
    ],
}


def main():
    config = load_config()
    enabled = get_enabled_channels(config)

    if not enabled:
        print("没有已启用的通知渠道。请在 notify_config.json 中设置 enabled=true。")
        return 1

    if "--list" in sys.argv:
        print("已启用的渠道：")
        for name in enabled:
            sender = CHANNELS.get(name)
            status = "已实现" if sender else "未实现（配置已预留）"
            print("  - %s: %s" % (name, status))
        return 0

    print("正在发送测试消息到 %d 个渠道..." % len(enabled))
    results = {}
    for name in enabled:
        sender = CHANNELS.get(name)
        if sender is None:
            results[name] = "未实现"
            print("  [跳过] %s：渠道模块未实现" % name)
            continue
        channel_config = (config.get("channels") or {}).get(name) or {}
        try:
            ok = sender(channel_config, SAMPLE_DATA)
            results[name] = "成功" if ok else "失败"
            print("  [%s] %s" % ("成功" if ok else "失败", name))
        except Exception as e:
            results[name] = "异常: %s" % type(e).__name__
            print("  [异常] %s: %s" % (name, type(e).__name__))

    print()
    print("测试结果汇总：")
    for name, result in results.items():
        print("  %s: %s" % (name, result))

    all_ok = all(r == "成功" for r in results.values())
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
