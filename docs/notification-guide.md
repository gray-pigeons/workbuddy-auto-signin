# 通知系统配置与集成指南

签到完成后，脚本可通过已配置的渠道（企业微信群机器人等）自动推送签到结果。本文档覆盖配置方法、消息格式、多平台字段适配与扩展新渠道的完整流程。

---

## 架构概览

```
notify/                          ← 通知系统包
├── __init__.py                 ← 统一入口：send_notification() / build_notify_data()
├── config.py                    ← 配置文件加载与校验
└── channels/                    ← 渠道模块（插件式）
    ├── __init__.py             ← 渠道注册表 CHANNELS
    └── wechat_work.py          ← 企业微信 webhook（首个实现）
notify_config.json              ← 全局配置文件（模板：notify_config.json.example）
notify_test.py                  ← 一键连通性测试脚本
```

**设计原则**：

- 纯 Python 标准库，零第三方依赖
- 渠道插件式扩展：新增渠道只需加模块 + 注册一行
- 通知失败绝不影响签到主流程（所有调用点用 try/except 包裹）
- 未配置或 `enabled: false` 的渠道自动跳过

---

## 配置文件

### 位置

优先级：

1. 环境变量 `WORKBUDDY_NOTIFY_CONFIG` 指向的文件
2. 脚本同目录的 `notify_config.json`

### 模板

复制 `notify_config.json.example` 为 `notify_config.json`，填入 webhook 地址即可：

```json
{
  "channels": {
    "wechat_work": {
      "enabled": true,
      "webhook_url": "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=你的KEY"
    },
    "dingtalk": {
      "enabled": false,
      "webhook_url": "",
      "secret": ""
    },
    "feishu": {
      "enabled": false,
      "webhook_url": "",
      "secret": ""
    },
    "generic_webhook": {
      "enabled": false,
      "webhook_url": "",
      "headers": {},
      "msgtype": "markdown"
    }
  }
}
```

> `notify_config.json` 含 webhook 地址，已加入 `.gitignore`，不要提交。

### 预留渠道

| 渠道 | 配置字段 | 状态 |
|---|---|---|
| 企业微信 | `webhook_url` | 已实现 |
| 钉钉 | `webhook_url` + `secret` | 配置已预留，模块待实现 |
| 飞书 | `webhook_url` + `secret` | 配置已预留，模块待实现 |
| 通用 Webhook | `webhook_url` + `headers` + `msgtype` | 配置已预留，模块待实现 |

---

## 消息格式

### 企业微信 Markdown 示例

```
## WorkBuddy 签到报告
> 2026-12-03T21:04  ·  auto

**汇总**: 3个账号  ·  成功领取 1  ·  已签 1  ·  失败 1  ·  本次 **+100 积分**

---

**[work]** ✅ 成功领取 100 积分
> 连续 7 天  ·  累计 5000 积分

**[home]** ✅ 今日已签
> 连续 16 天  ·  累计 3200 积分

**[dev]** ❌ 该账号的登录凭据已于 2026-11-01 10:00 过期
```

### 通知数据结构

```json
{
  "platform": "WorkBuddy",
  "timestamp": "2026-12-03T21:04:09+08:00",
  "trigger": "auto",
  "summary": {
    "total_accounts": 3,
    "claimed_count": 1,
    "already_count": 1,
    "failed_count": 1,
    "total_credits_gained": 100
  },
  "accounts": [
    {
      "name": "work",
      "uid": "a1b2c3d4…",
      "result": "CLAIMED",
      "success": true,
      "credits_gained": 100,
      "total_credits": 5000,
      "streak_days": 7,
      "credit": 100,
      "report": "成功领取 100 积分（连续 7 天，累计 5000 积分）",
      "credits_expiring": []
    }
  ]
}
```

### 积分过期字段

`credits_expiring` 当前默认为空数组——签到 API 不返回积分过期信息。预留结构：

```json
"credits_expiring": [
  {
    "amount": 200,
    "expires_at": "2026-12-31T23:59:59+08:00",
    "days_left": 28,
    "description": "签到积分"
  }
]
```

待逆向到积分明细接口后，在 `signin.py` 中补充查询逻辑即可填充，不影响通知系统本身。7 天内过期的积分会在 markdown 消息中显示 ⏰ 提醒。

---

## 多平台字段适配

三个签到脚本的输出结构不同，通知系统通过 fallback 链统一处理：

| 概念 | WorkBuddy (signin.py) | Qoder CN (qoder_signin.py) | TRAE SOLO CN (trae_signin.py) |
|---|---|---|---|
| 本次积分 | `credit` / `credits_gained` | `credits` | `credits` + `extra_credits`（脚本侧合并） |
| 总积分 | `total_credits` | — | — |
| 连签天数 | `streak_days` | — | — |
| 结果码 | `result` (CLAIMED/ALREADY/…) | `result` (CLAIMED/ALREADY/…) | `result` (CLAIMED/ALREADY/…) |

`_account_row_from_out()` 的取值逻辑：

```
credits_gained ← credits_gained → credit → credits
credit         ← credit → credits
```

TRAE 的 `credits` + `extra_credits` 在 `trae_signin.py` 的 `_send_notify()` 中合并为 `credits_gained` 和 `credit` 后传入通知系统。

---

## 集成点

### signin.py（WorkBuddy）

两处集成点，均在 `emit()` 之后调用 `_send_notify()`：

1. **多账号轮转**（`_run_rotation`）：每个账号 row 补充 `credits_gained` / `total_credits` / `streak_days` / `credit` 字段；轮询空跑（`quiet_all=True`）不推送
2. **单账号**（`_run`）：`auto` / `silent` 路径 emit 后推送；轮询 `quiet=True` 时跳过

### qoder_signin.py（Qoder CN）

`run()` 中 `auto` / `silent` 路径 emit 后调用 `_send_notify("Qoder CN", out, action, quiet=quiet)`；`doctor` / `status` 跳过；登录态过期（AUTH_REJECTED）也推送。

### trae_signin.py（TRAE SOLO CN）

`main()` 中 emit 后调用 `_send_notify("TRAE SOLO CN", out, action)`；`doctor` 跳过；`silent` 模式下 ALREADY / INACTIVE 不推送。

---

## 一键测试

```bash
python notify_test.py          # 发送测试消息到所有已启用渠道
python notify_test.py --list   # 只列出已启用的渠道
```

---

## 扩展新渠道

新增通知渠道只需 3 步：

### 1. 创建渠道模块

在 `notify/channels/` 下新建文件，实现 `send(channel_config, data) -> bool`：

```python
# notify/channels/dingtalk.py
import json
import urllib.request

def send(channel_config, data):
    webhook_url = channel_config.get("webhook_url")
    if not webhook_url:
        return False
    # 构造消息内容
    content = _build_message(data)
    payload = json.dumps({"msgtype": "markdown", "markdown": {"content": content}}).encode()
    req = urllib.request.Request(webhook_url, data=payload,
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = json.loads(resp.read())
            return body.get("errcode") == 0
    except Exception:
        return False
```

### 2. 注册渠道

在 `notify/channels/__init__.py` 的 `CHANNELS` 字典添加一行：

```python
from notify.channels import dingtalk

CHANNELS = {
    "wechat_work": wechat_work.send,
    "dingtalk": dingtalk.send,       # 新增
}
```

### 3. 配置启用

在 `notify_config.json` 中设置 `enabled: true` 并填写参数。

---

## 常见陷阱

| 陷阱 | 说明 |
|---|---|
| 循环导入 | `notify/channels.py` 与 `notify/channels/` 目录同名冲突；基类应放在 `channels/__init__.py` 内 |
| CHANNELS 绑定时机 | `CHANNELS` 字典在导入时绑定函数引用，patch 模块属性不会影响已注册引用；测试时用 `patch.dict(CHANNELS, ...)` |
| 单账号双重处理 | `build_notify_data` 中单账号路径不应再遍历 `accounts` 列表，直接提取一次 |
| 积分合并遗漏 | TRAE 的 `credits` + `extra_credits` 须在脚本侧合并后再传入，否则 markdown 显示偏低 |
| 分隔符字符 | markdown 中用 `·`（U+00B7），不要用半角片假名中点（U+FF65） |

---

## 测试

```bash
python -m unittest tests.test_notify -v
```

测试覆盖：配置加载、markdown 构造、HTTP 发送（mock）、数据构造、渠道注册表、quiet 模式逻辑。
