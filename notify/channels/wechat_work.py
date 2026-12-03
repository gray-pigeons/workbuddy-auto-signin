"""企业微信群机器人 Webhook 通知渠道。

企业微信群机器人支持通过 Webhook URL 发送消息，支持三种消息类型：
  - text: 纯文本
  - markdown: Markdown 格式（推荐，排版更丰富）
  - news: 图文消息

本渠道使用 markdown 格式，将签到结果排版为可读性强的消息。

Webhook URL 格式：
  https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=<KEY>

配置项：
  enabled:    true
  webhook_url: 完整的 webhook 地址（含 key 参数）
"""

import json
import urllib.request
import urllib.error


def send(channel_config, data):
    """发送企业微信 markdown 消息。

    Args:
        channel_config: {"webhook_url": "...", "enabled": true}
        data: 通知数据 dict（见 notify/__init__.py build_notify_data）

    Returns:
        True 发送成功，False 发送失败。
    """
    webhook_url = channel_config.get("webhook_url")
    if not webhook_url or not isinstance(webhook_url, str):
        return False

    content = _build_markdown(data)
    if not content:
        return False

    payload = json.dumps({
        "msgtype": "markdown",
        "markdown": {"content": content},
    }, ensure_ascii=False).encode("utf-8")

    req = urllib.request.Request(
        webhook_url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            # 企业微信返回 {"errcode": 0, "errmsg": "ok"} 表示成功
            return body.get("errcode") == 0
    except (urllib.error.URLError, OSError, ValueError):
        return False


def _build_markdown(data):
    """将通知数据构造为企业微信 markdown 消息内容。"""
    platform = data.get("platform", "")
    timestamp = data.get("timestamp", "")
    trigger = data.get("trigger", "")
    summary = data.get("summary", {})
    accounts = data.get("accounts", [])

    # 头部
    lines = ["## %s 签到报告" % platform]
    # 时间行
    time_parts = []
    if timestamp:
        # 截取到分钟，去掉时区偏移让消息更紧凑
        time_parts.append(timestamp[:16])
    if trigger:
        time_parts.append(trigger)
    if time_parts:
        lines.append("> %s" % "  ·  ".join(time_parts))
    lines.append("")

    # 汇总行
    total = summary.get("total_accounts", len(accounts))
    claimed = summary.get("claimed_count", 0)
    already = summary.get("already_count", 0)
    failed = summary.get("failed_count", 0)
    credits = summary.get("total_credits_gained", 0)

    summary_parts = ["%d个账号" % total]
    if claimed:
        summary_parts.append("成功领取 %d" % claimed)
    if already:
        summary_parts.append("已签 %d" % already)
    if failed:
        summary_parts.append("失败 %d" % failed)
    if credits:
        summary_parts.append("本次 **+%d 积分**" % credits)

    lines.append("**汇总**: %s" % "  ·  ".join(summary_parts))
    lines.append("")

    # 分隔线
    if accounts:
        lines.append("---")
        lines.append("")

    # 各账号明细
    for acct in accounts:
        name = acct.get("name", "?")
        result = acct.get("result", "")
        success = acct.get("success", False)
        credits_gained = acct.get("credits_gained", 0)
        total_credits = acct.get("total_credits")
        streak_days = acct.get("streak_days")
        credit = acct.get("credit")
        report = acct.get("report", "")
        expiring = acct.get("credits_expiring", [])

        if success and result == "CLAIMED":
            emoji = "✅"
            desc = "成功领取 %d 积分" % (credit if credit is not None else credits_gained)
        elif success and result == "ALREADY":
            emoji = "✅"
            desc = "今日已签"
        elif result == "INACTIVE":
            emoji = "⏸️"
            desc = "签到活动未开启"
        else:
            emoji = "❌"
            desc = report or result

        lines.append("**[%s]** %s %s" % (name, emoji, desc))

        # 详情行
        detail_parts = []
        if streak_days is not None:
            detail_parts.append("连续 %d 天" % streak_days)
        if total_credits is not None:
            detail_parts.append("累计 %d 积分" % total_credits)
        if detail_parts:
            lines.append("> %s" % "  ·  ".join(detail_parts))

        # 积分过期提醒
        if expiring:
            for exp in expiring:
                amount = exp.get("amount", 0)
                expires_at = exp.get("expires_at", "")
                days_left = exp.get("days_left", "")
                if days_left is not None and days_left <= 7:
                    warn = "⏰ %d 积分 %s天后过期" % (amount, days_left)
                    if expires_at:
                        warn += "（%s）" % expires_at[:10]
                    lines.append("> %s" % warn)

        lines.append("")

    return "\n".join(lines).strip()
