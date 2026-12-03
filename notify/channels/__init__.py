"""渠道注册表与基类。

新增通知渠道只需两步：
  1. 在 notify/channels/ 下新建模块，实现 send(channel_config, data) -> bool
  2. 在本文件的 CHANNELS 字典中注册
"""


class ChannelError(Exception):
    """渠道发送失败；消息不含敏感信息。"""
    pass


from notify.channels import wechat_work

# 渠道名 → 发送函数
# 每个函数签名：send(channel_config: dict, data: dict) -> bool
CHANNELS = {
    "wechat_work": wechat_work.send,
    # 以下渠道已预留配置结构，待实现：
    # "dingtalk": dingtalk.send,
    # "feishu": feishu.send,
    # "generic_webhook": generic_webhook.send,
}
