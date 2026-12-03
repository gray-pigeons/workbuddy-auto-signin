"""通知系统：签到完成后通过已配置的渠道推送消息。

设计原则：
  - 纯 Python 标准库，零第三方依赖（与项目整体一致）。
  - 渠道插件式扩展：新增渠道只需在 channels/ 下加一个模块并注册。
  - 通知失败绝不影响签到主流程——所有调用点都用 try/except 包裹。
  - 未配置或 enabled=false 的渠道自动跳过。

用法（在 signin.py 中）：
  from notify import send_notification
  send_notification("WorkBuddy", notify_data)
"""

import os
import sys

# 确保能 import 到同目录下的 notify 包
_script_dir = os.path.dirname(os.path.abspath(__file__))
if _script_dir not in sys.path:
    sys.path.insert(0, _script_dir)

from notify.config import load_config, get_enabled_channels
from notify.channels import CHANNELS


def build_notify_data(platform, out, action="auto"):
    """从签到输出构造通知数据结构。

    Args:
        platform: 平台名，如 "WorkBuddy"。
        out: signin.py 的输出 dict（单账号或多账号 ALL）。
        action: 触发命令（auto / silent / silent-poll 等）。

    Returns:
        通知数据 dict，结构见 notify_config.json.example 中的注释。
    """
    from datetime import datetime

    raw_accounts = out.get("accounts")
    if raw_accounts is None:
        # 单账号路径：out 本身就是单账号结果，直接提取一次
        rows = []
        single = _account_row_from_out(out, "客户端当前登录")
        if single:
            rows.append(single)
    else:
        rows = []
        for raw in raw_accounts:
            row = _account_row_from_out(raw, raw.get("account", "客户端当前登录"))
            if row:
                rows.append(row)

    claimed = sum(1 for r in rows if r["result"] == "CLAIMED")
    already = sum(1 for r in rows if r["result"] == "ALREADY")
    failed = sum(1 for r in rows if not r["success"])

    total_credits = sum(r["credits_gained"] for r in rows)

    return {
        "platform": platform,
        "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
        "trigger": action,
        "summary": {
            "total_accounts": len(rows),
            "claimed_count": claimed,
            "already_count": already,
            "failed_count": failed,
            "total_credits_gained": total_credits,
        },
        "accounts": rows,
    }


def _account_row_from_out(raw, default_name):
    """从签到输出 dict 提取通知所需的单账号字段。

    兼容三个平台的字段名差异：
      WorkBuddy (signin.py):  credit / credits_gained / total_credits / streak_days
      Qoder CN  (qoder):     credits（领取到的 Credits 数）
      TRAE SOLO (trae):      credits + extra_credits（签到奖励 + 额外奖励）
    """
    if not isinstance(raw, dict):
        return None

    result = raw.get("result", "")
    success = result in ("CLAIMED", "ALREADY", "INACTIVE")

    # credits_gained：优先 credits_gained → credit → credits
    cg = raw.get("credits_gained")
    if cg is None:
        cg = raw.get("credit")
    if cg is None:
        cg = raw.get("credits")
    credits_gained = _safe_int(cg, 0)

    # credit：优先 credit → credits（用于 markdown 中"成功领取 N 积分"的展示）
    credit = raw.get("credit")
    if credit is None:
        credit = raw.get("credits")

    return {
        "name": raw.get("account") or default_name,
        "uid": raw.get("uid") or raw.get("uid_hint") or "",
        "result": result,
        "success": success,
        "credits_gained": credits_gained,
        "total_credits": raw.get("total_credits"),
        "streak_days": raw.get("streak_days"),
        "credit": credit,
        "report": raw.get("report", ""),
        "credits_expiring": raw.get("credits_expiring", []),
    }


def _safe_int(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def send_notification(platform, out, action="auto"):
    """发送签到通知到所有已启用的渠道。

    Args:
        platform: 平台名（WorkBuddy / Qoder CN / TRAE SOLO CN）。
        out: 签到输出 dict。
        action: 触发命令名。

    任何异常都被吞掉——通知是锦上添花，绝不能拖垮签到。
    """
    try:
        config = load_config()
        enabled = get_enabled_channels(config)
        if not enabled:
            return

        data = build_notify_data(platform, out, action)

        for channel_name in enabled:
            sender = CHANNELS.get(channel_name)
            if sender is None:
                continue
            channel_config = (config.get("channels") or {}).get(channel_name) or {}
            try:
                sender(channel_config, data)
            except Exception:
                pass  # 单个渠道失败不影响其他渠道
    except Exception:
        pass  # 通知系统自身的任何异常都不影响签到


def send_notification_if_noteworthy(platform, out, action, quiet):
    """轮询模式下仅在非静默（有值得关注的事件）时发送通知。

    quiet=True 表示全部账号都是空跑（已签 + 成长中心无可领项），
    此时不推送，避免每 4 小时刷屏。
    """
    if quiet:
        return
    send_notification(platform, out, action)
