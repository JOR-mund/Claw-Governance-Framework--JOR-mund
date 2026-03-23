"""
adapters.feishu
~~~~~~~~~~~~~~~

Feishu (Lark) integration for CGF-CLAW.

Quick start::

    from adapters.feishu import FeishuClawAdapter, FeishuNotifier, FeishuBotServer
"""
from adapters.feishu.notifier import FeishuNotifier
from adapters.feishu.adapter  import FeishuClawAdapter
from adapters.feishu.bot      import FeishuBotServer

__all__ = ["FeishuNotifier", "FeishuClawAdapter", "FeishuBotServer"]
