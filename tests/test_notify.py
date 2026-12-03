"""通知系统：配置加载、企业微信渠道、数据构造与发送。

不联网：使用 mock 替换 HTTP 请求；不碰真实凭据。
"""

import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch, MagicMock

import notify
import notify.config
import notify.channels
from notify.channels import wechat_work

# 安全网：确保测试中不会发出真实的 HTTP 请求
_urlopen_patcher = patch("urllib.request.urlopen")
_urlopen_patcher.start()


class ConfigTestCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config_path = os.path.join(self.temp.name, "notify_config.json")
        self.environment = patch.dict(os.environ, {
            "WORKBUDDY_NOTIFY_CONFIG": self.config_path,
        })
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def write_config(self, data):
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def test_load_config_missing_file(self):
        config = notify.config.load_config()
        self.assertEqual(config, {"channels": {}})

    def test_load_config_valid(self):
        self.write_config({
            "channels": {
                "wechat_work": {"enabled": True, "webhook_url": "https://example.com/hook"},
            }
        })
        config = notify.config.load_config()
        self.assertTrue(config["channels"]["wechat_work"]["enabled"])

    def test_load_config_invalid_json(self):
        with open(self.config_path, "w", encoding="utf-8") as f:
            f.write("{not valid json")
        config = notify.config.load_config()
        self.assertEqual(config, {"channels": {}})

    def test_load_config_missing_enabled_field(self):
        self.write_config({
            "channels": {
                "wechat_work": {"webhook_url": "https://example.com/hook"},
            }
        })
        config = notify.config.load_config()
        self.assertFalse(config["channels"]["wechat_work"]["enabled"])

    def test_get_enabled_channels(self):
        self.write_config({
            "channels": {
                "wechat_work": {"enabled": True, "webhook_url": "https://a.com"},
                "dingtalk": {"enabled": False, "webhook_url": "https://b.com"},
                "feishu": {"enabled": True, "webhook_url": "https://c.com"},
            }
        })
        config = notify.config.load_config()
        enabled = notify.config.get_enabled_channels(config)
        self.assertEqual(set(enabled), {"wechat_work", "feishu"})

    def test_no_config_returns_empty(self):
        """环境变量指向不存在的文件时返回空配置。"""
        with patch.dict(os.environ, {"WORKBUDDY_NOTIFY_CONFIG": "/nonexistent/path.json"}):
            config = notify.config.load_config()
            self.assertEqual(config, {"channels": {}})


class MarkdownBuilderTestCase(unittest.TestCase):
    """测试企业微信 markdown 消息构造。"""

    def _sample_data(self):
        return notify.build_notify_data("WorkBuddy", {
            "result": "ALL",
            "accounts": [
                {
                    "account": "work", "uid": "a1b2c3d4…", "result": "CLAIMED",
                    "code": 0, "report": "成功领取 100 积分",
                    "credits_gained": 100, "total_credits": 5000,
                    "streak_days": 7, "credit": 100,
                },
                {
                    "account": "home", "uid": "e5f6g7h8…", "result": "ALREADY",
                    "code": 0, "report": "今日已签过",
                    "credits_gained": 0, "total_credits": 3200,
                    "streak_days": 16, "credit": None,
                },
                {
                    "account": "dev", "uid": "i9j0k1l2…", "result": "EXPIRED",
                    "code": 1, "report": "登录凭据已过期",
                    "credits_gained": 0, "total_credits": None,
                    "streak_days": None, "credit": None,
                },
            ],
            "credits_gained": 100,
        }, "auto")

    def test_markdown_contains_platform_name(self):
        data = self._sample_data()
        md = wechat_work._build_markdown(data)
        self.assertIn("WorkBuddy", md)

    def test_markdown_contains_account_names(self):
        data = self._sample_data()
        md = wechat_work._build_markdown(data)
        self.assertIn("work", md)
        self.assertIn("home", md)
        self.assertIn("dev", md)

    def test_markdown_contains_credit_summary(self):
        data = self._sample_data()
        md = wechat_work._build_markdown(data)
        self.assertIn("3个账号", md)
        self.assertIn("成功领取 1", md)
        self.assertIn("+100 积分", md)

    def test_markdown_contains_streak_and_total(self):
        data = self._sample_data()
        md = wechat_work._build_markdown(data)
        self.assertIn("连续 7 天", md)
        self.assertIn("累计 5000 积分", md)

    def test_markdown_failed_account_shows_error(self):
        data = self._sample_data()
        md = wechat_work._build_markdown(data)
        self.assertIn("❌", md)
        self.assertIn("登录凭据已过期", md)

    def test_markdown_with_expiring_credits(self):
        data = self._sample_data()
        data["accounts"][0]["credits_expiring"] = [
            {"amount": 200, "expires_at": "2026-12-31T23:59:59+08:00", "days_left": 5},
        ]
        md = wechat_work._build_markdown(data)
        self.assertIn("200 积分", md)
        self.assertIn("5天后过期", md)

    def test_markdown_without_expiring_credits(self):
        data = self._sample_data()
        md = wechat_work._build_markdown(data)
        # 不应出现积分过期提醒（⏰ 标记），"已过期"在账号报告中是正常文案
        self.assertNotIn("⏰", md)
        self.assertNotIn("天后过期", md)

    def test_markdown_empty_accounts(self):
        data = notify.build_notify_data("WorkBuddy", {"result": "ALL", "accounts": []}, "auto")
        md = wechat_work._build_markdown(data)
        self.assertIn("0个账号", md)


class WeChatWorkSendTestCase(unittest.TestCase):
    """测试企业微信 webhook 发送（mock HTTP）。"""

    def setUp(self):
        self.config = {"webhook_url": "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=test123"}

    def test_send_success(self):
        data = notify.build_notify_data("WorkBuddy", {
            "result": "ALL",
            "accounts": [{
                "account": "work", "result": "CLAIMED", "report": "成功领取 100 积分",
                "credits_gained": 100, "total_credits": 5000, "streak_days": 7, "credit": 100,
            }],
            "credits_gained": 100,
        }, "auto")

        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps({"errcode": 0, "errmsg": "ok"}).encode()
        mock_response.__enter__ = MagicMock(return_value=mock_response)
        mock_response.__exit__ = MagicMock(return_value=False)

        with patch("urllib.request.urlopen", return_value=mock_response) as mock_urlopen:
            result = wechat_work.send(self.config, data)
            self.assertTrue(result)
            mock_urlopen.assert_called_once()

    def test_send_server_error(self):
        data = notify.build_notify_data("WorkBuddy", {
            "result": "ALL",
            "accounts": [{
                "account": "work", "result": "CLAIMED", "report": "成功领取 100 积分",
                "credits_gained": 100, "total_credits": 5000, "streak_days": 7, "credit": 100,
            }],
            "credits_gained": 100,
        }, "auto")

        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps({"errcode": 400, "errmsg": "error"}).encode()
        mock_response.__enter__ = MagicMock(return_value=mock_response)
        mock_response.__exit__ = MagicMock(return_value=False)

        with patch("urllib.request.urlopen", return_value=mock_response):
            result = wechat_work.send(self.config, data)
            self.assertFalse(result)

    def test_send_network_error(self):
        data = notify.build_notify_data("WorkBuddy", {
            "result": "ALL",
            "accounts": [{
                "account": "work", "result": "CLAIMED", "report": "成功领取 100 积分",
                "credits_gained": 100, "total_credits": 5000, "streak_days": 7, "credit": 100,
            }],
            "credits_gained": 100,
        }, "auto")

        with patch("urllib.request.urlopen", side_effect=OSError("network error")):
            result = wechat_work.send(self.config, data)
            self.assertFalse(result)

    def test_send_missing_webhook_url(self):
        data = notify.build_notify_data("WorkBuddy", {"result": "ALL", "accounts": []}, "auto")
        result = wechat_work.send({}, data)
        self.assertFalse(result)

    def test_send_empty_webhook_url(self):
        data = notify.build_notify_data("WorkBuddy", {"result": "ALL", "accounts": []}, "auto")
        result = wechat_work.send({"webhook_url": ""}, data)
        self.assertFalse(result)


class BuildNotifyDataTestCase(unittest.TestCase):
    """测试通知数据构造。"""

    def test_multi_account_data(self):
        out = {
            "result": "ALL",
            "total": 2,
            "accounts": [
                {"account": "work", "result": "CLAIMED", "report": "成功领取 100 积分",
                 "credits_gained": 100, "total_credits": 5000, "streak_days": 7, "credit": 100},
                {"account": "home", "result": "ALREADY", "report": "今日已签过",
                 "credits_gained": 0, "total_credits": 3200, "streak_days": 16, "credit": None},
            ],
            "credits_gained": 100,
        }
        data = notify.build_notify_data("WorkBuddy", out, "auto")
        self.assertEqual(data["platform"], "WorkBuddy")
        self.assertEqual(data["summary"]["total_accounts"], 2)
        self.assertEqual(data["summary"]["claimed_count"], 1)
        self.assertEqual(data["summary"]["already_count"], 1)
        self.assertEqual(data["summary"]["failed_count"], 0)
        self.assertEqual(data["summary"]["total_credits_gained"], 100)
        self.assertEqual(len(data["accounts"]), 2)
        self.assertTrue(data["accounts"][0]["success"])
        self.assertTrue(data["accounts"][1]["success"])

    def test_single_account_data(self):
        """单账号路径：out 本身就是单账号结果，没有 accounts 列表。"""
        out = {
            "result": "CLAIMED",
            "report": "成功领取 100 积分",
            "credit": 100,
            "total_credits": 5000,
            "streak_days": 7,
            "credits_gained": 100,
        }
        data = notify.build_notify_data("WorkBuddy", out, "auto")
        self.assertEqual(data["summary"]["total_accounts"], 1)
        self.assertEqual(data["accounts"][0]["name"], "客户端当前登录")
        self.assertTrue(data["accounts"][0]["success"])

    def test_single_account_with_label(self):
        out = {
            "result": "CLAIMED",
            "account": "work",
            "report": "成功领取 100 积分",
            "credit": 100,
            "total_credits": 5000,
            "streak_days": 7,
            "credits_gained": 100,
        }
        data = notify.build_notify_data("WorkBuddy", out, "auto")
        self.assertEqual(data["accounts"][0]["name"], "work")

    def test_failed_account_marked_unsuccessful(self):
        out = {
            "result": "ALL",
            "accounts": [
                {"account": "dev", "result": "EXPIRED", "report": "凭据过期",
                 "credits_gained": 0, "total_credits": None, "streak_days": None, "credit": None},
            ],
            "credits_gained": 0,
        }
        data = notify.build_notify_data("WorkBuddy", out, "auto")
        self.assertFalse(data["accounts"][0]["success"])
        self.assertEqual(data["summary"]["failed_count"], 1)

    def test_empty_accounts(self):
        out = {"result": "ALL", "accounts": [], "credits_gained": 0}
        data = notify.build_notify_data("WorkBuddy", out, "auto")
        self.assertEqual(data["summary"]["total_accounts"], 0)
        self.assertEqual(data["accounts"], [])


class SendNotificationTestCase(unittest.TestCase):
    """测试 send_notification 整体流程（mock 渠道）。"""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config_path = os.path.join(self.temp.name, "notify_config.json")
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump({"channels": {"wechat_work": {
                "enabled": True, "webhook_url": "https://example.com/hook"
            }}}, f)
        self.environment = patch.dict(os.environ, {
            "WORKBUDDY_NOTIFY_CONFIG": self.config_path,
        })
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def test_send_notification_calls_enabled_channel(self):
        out = {
            "result": "ALL",
            "accounts": [{
                "account": "work", "result": "CLAIMED", "report": "成功领取 100 积分",
                "credits_gained": 100, "total_credits": 5000, "streak_days": 7, "credit": 100,
            }],
            "credits_gained": 100,
        }

        with patch.dict(notify.channels.CHANNELS, {"wechat_work": MagicMock(return_value=True)}, clear=False):
            notify.send_notification("WorkBuddy", out, "auto")
            notify.channels.CHANNELS["wechat_work"].assert_called_once()

    def test_send_notification_skips_disabled_channel(self):
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump({"channels": {"wechat_work": {
                "enabled": False, "webhook_url": "https://example.com/hook"
            }}}, f)

        out = {"result": "ALL", "accounts": [], "credits_gained": 0}

        with patch("notify.channels.wechat_work.send", return_value=True) as mock_send:
            notify.send_notification("WorkBuddy", out, "auto")
            mock_send.assert_not_called()

    def test_send_notification_swallows_channel_error(self):
        out = {
            "result": "ALL",
            "accounts": [{
                "account": "work", "result": "CLAIMED", "report": "成功领取 100 积分",
                "credits_gained": 100, "total_credits": 5000, "streak_days": 7, "credit": 100,
            }],
            "credits_gained": 100,
        }

        with patch.dict(notify.channels.CHANNELS, {"wechat_work": MagicMock(side_effect=RuntimeError("boom"))}, clear=False):
            # 不应抛异常
            notify.send_notification("WorkBuddy", out, "auto")

    def test_send_notification_if_noteworthy_quiet(self):
        """quiet=True 时不发送通知。"""
        out = {
            "result": "ALL",
            "accounts": [{
                "account": "work", "result": "ALREADY", "report": "今日已签",
                "credits_gained": 0, "total_credits": 5000, "streak_days": 7, "credit": None,
            }],
            "credits_gained": 0,
        }

        with patch("notify.channels.wechat_work.send", return_value=True) as mock_send:
            notify.send_notification_if_noteworthy("WorkBuddy", out, "silent-poll", quiet=True)
            mock_send.assert_not_called()

    def test_send_notification_if_noteworthy_not_quiet(self):
        """quiet=False 时发送通知。"""
        out = {
            "result": "ALL",
            "accounts": [{
                "account": "work", "result": "CLAIMED", "report": "成功领取 100 积分",
                "credits_gained": 100, "total_credits": 5000, "streak_days": 7, "credit": 100,
            }],
            "credits_gained": 100,
        }

        with patch.dict(notify.channels.CHANNELS, {"wechat_work": MagicMock(return_value=True)}, clear=False):
            notify.send_notification_if_noteworthy("WorkBuddy", out, "silent-poll", quiet=False)
            notify.channels.CHANNELS["wechat_work"].assert_called_once()


class ChannelRegistryTestCase(unittest.TestCase):
    """测试渠道注册表。"""

    def test_wechat_work_registered(self):
        self.assertIn("wechat_work", notify.channels.CHANNELS)
        self.assertTrue(callable(notify.channels.CHANNELS["wechat_work"]))

    def test_dingtalk_not_registered(self):
        self.assertNotIn("dingtalk", notify.channels.CHANNELS)

    def test_feishu_not_registered(self):
        self.assertNotIn("feishu", notify.channels.CHANNELS)


if __name__ == "__main__":
    unittest.main()
