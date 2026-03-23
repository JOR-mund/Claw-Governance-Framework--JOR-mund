"""
core.runtime.wizard
~~~~~~~~~~~~~~~~~~~~

Transport-agnostic CGF setup wizard state machine.

``WizardSession`` encodes the exact same five-section questionnaire as
``cgf_init.py`` but as a message-in / message-out state machine so that
any two-way bot backend (Feishu, Slack, Telegram, Discord, …) can drive
it without duplicating question logic.

Usage (from a bot handler)::

    from core.runtime.wizard import WizardSession

    sessions: dict[str, WizardSession] = {}

    def on_message(user_id: str, text: str) -> str:
        if text.strip() == "/setup":
            sessions[user_id] = WizardSession(user_id)
            return sessions[user_id].first_prompt()
        session = sessions.get(user_id)
        if session:
            reply = session.process_answer(text)
            if session.done:
                del sessions[user_id]
            return reply
        return "发送 /setup 开始配置向导。"
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional, Tuple

_ROOT = Path(__file__).resolve().parents[2]

# ── Step definitions ──────────────────────────────────────────────────────────
# (state, prompt_text, options_or_None, (section, field))
# options=None  → free-text
# options=[…]   → user replies with a number 1..N

_STEPS: list[Tuple] = [
    ("name",
     "👋 欢迎使用 CGF-CLAW 配置向导！\n\n请输入 Profile 名称（用作文件夹名）：",
     None, ("identity", "name")),

    ("use_case",
     "请选择主要使用场景：\n1) 个人助手 / 笔记\n2) 本地编程辅助\n3) 文件文档管理\n4) 运维 / 自动化",
     ["assistant", "coding", "files", "ops"], ("identity", "use_case")),

    ("namespace",
     "请输入内存命名空间（直接回车使用 profile 名称）：",
     None, ("identity", "namespace")),

    ("want_memory",
     "是否开启持久记忆（跨会话记住信息）？\n1) 是\n2) 否",
     ["yes", "no"], ("permissions", "want_memory")),

    ("allow_write",
     "文件写入策略：\n1) 直接写入\n2) 每次询问\n3) 禁止写入",
     ["allow", "ask", "deny"], ("permissions", "allow_write")),

    ("allow_exec",
     "Shell 命令执行策略：\n1) 每次询问\n2) 禁止执行",
     ["ask", "deny"], ("permissions", "allow_exec")),

    ("task_length",
     "典型任务时长：\n1) 短（< 1 min → 超时 120 s）\n2) 中（1–5 min → 超时 300 s）\n3) 长（> 5 min → 超时 900 s）",
     ["short", "medium", "long"], ("heartbeat", "task_length")),

    ("auto_hb",
     "是否启动后台心跳 runner（中/长任务推荐）？\n1) 是\n2) 否",
     ["yes", "no"], ("heartbeat", "auto_heartbeat")),

    ("hb_tick",
     "心跳 runner tick 间隔（秒，直接回车使用推荐值）：",
     None, ("heartbeat", "heartbeat_tick")),

    ("want_hb_db",
     "是否持久化心跳记录到 SQLite？\n1) 是\n2) 否",
     ["yes", "no"], ("heartbeat", "want_hb_db")),

    ("hb_db_path",
     "心跳数据库路径（直接回车使用默认）：",
     None, ("heartbeat", "heartbeat_db")),

    ("want_server",
     "是否启动心跳 metrics HTTP 服务器？\n1) 是\n2) 否",
     ["yes", "no"], ("heartbeat", "want_server")),

    ("server_port",
     "metrics 服务端口（直接回车使用 9101）：",
     None, ("heartbeat", "heartbeat_server_port")),

    ("confirm", None, None, None),   # dynamic summary step
]

_TIMEOUT_MAP = {"short": 120, "medium": 300, "long": 900}

# Steps that are skipped when a condition is False
_CONDITIONAL: Dict[str, str] = {
    "hb_tick":    "auto_hb_bool",
    "hb_db_path": "want_hb_db_bool",
    "server_port": "want_server_bool",
}


class WizardSession:
    """
    One per user; holds all partial answers and drives the step sequence.

    Attributes
    ----------
    done : bool
        True after the wizard completes (files written or cancelled).
    """

    def __init__(self, user_id: str) -> None:
        self.user_id   = user_id
        self.step_idx  = 0
        self.done      = False
        self.cfg: Dict[str, Any] = {
            "identity":    {"name": "my-agent", "use_case": "assistant", "namespace": "my-agent"},
            "permissions": {"want_memory": True, "allow_write": "ask", "allow_exec": "deny"},
            "heartbeat":   {
                "task_length": "medium", "heartbeat_timeout": 300,
                "auto_heartbeat": False, "heartbeat_tick": 30.0,
                "want_hb_db": False, "heartbeat_db": None,
                "want_server": False, "heartbeat_server_port": None,
            },
            "feishu":      {"enabled": False},
            "advanced":    {"memory_db": None},
        }
        # mutable skip-condition flags (updated as answers come in)
        self._flags: Dict[str, bool] = {
            "auto_hb_bool":       False,
            "want_hb_db_bool":    False,
            "want_server_bool":   False,
        }

    # ---- navigation ----

    def first_prompt(self) -> str:
        return _STEPS[0][1]  # type: ignore[return-value]

    def _current(self) -> Optional[Tuple]:
        if self.step_idx >= len(_STEPS):
            return None
        return _STEPS[self.step_idx]

    def _skip(self, step: Tuple) -> bool:
        flag_key = _CONDITIONAL.get(step[0])
        return bool(flag_key and not self._flags.get(flag_key, False))

    def _advance(self) -> None:
        self.step_idx += 1
        while self.step_idx < len(_STEPS) and self._skip(_STEPS[self.step_idx]):
            self.step_idx += 1

    # ---- answer processing ----

    def process_answer(self, text: str) -> str:
        """Apply *text* to the current step. Returns the next prompt or result message."""
        step = self._current()
        if step is None or self.done:
            return "向导已完成。发送 /setup 重新开始。"

        state, prompt, options, cfg_path = step

        # confirm step
        if state == "confirm":
            if text.strip() in ("1", "y", "yes", "确认", "确定", "ok"):
                self.done = True
                return self._write_files()
            else:
                self.done = True
                return "❌ 已取消。发送 /setup 重新开始。"

        # option menu
        if options:
            if text.isdigit() and 1 <= int(text) <= len(options):
                value = options[int(text) - 1]
            elif text in options:
                value = text
            else:
                return f"⚠️ 请输入 1–{len(options)} 之间的数字。\n\n{prompt}"
        else:
            value = text.strip()

        # apply value to cfg
        self._apply(state, value, cfg_path)
        self._advance()

        nxt = self._current()
        if nxt is None:
            return "（内部错误：无下一步）"
        if nxt[0] == "confirm":
            return self._summary()
        return nxt[1] or ""

    def _apply(self, state: str, value: str, cfg_path: Optional[Tuple]) -> None:
        if cfg_path is None:
            return
        section_key, field = cfg_path
        section = self.cfg[section_key]

        if state == "name":
            import re as _re
            v = value.replace(" ", "-").lower()
            # Strip path-traversal characters; allow only safe slug chars
            v = _re.sub(r"[^a-z0-9\-_]", "", v) or "my-agent"
            section["name"] = v
            self.cfg["identity"]["namespace"] = v

        elif state == "namespace":
            import re as _re
            raw_ns = value.strip() or self.cfg["identity"]["name"]
            # Allow only safe slug characters — same rules as the profile name
            # so that the namespace can be used as a filesystem label and DB tag
            # without special-character injection risks.
            raw_ns = _re.sub(r"[^a-z0-9\-_]", "", raw_ns.lower().replace(" ", "-")) or self.cfg["identity"]["name"]
            section["namespace"] = raw_ns

        elif state == "want_memory":
            section["want_memory"] = (value == "yes")

        elif state == "auto_hb":
            flag = (value == "yes")
            section["auto_heartbeat"] = flag
            self._flags["auto_hb_bool"] = flag

        elif state == "want_hb_db":
            flag = (value == "yes")
            section["want_hb_db"] = flag
            self._flags["want_hb_db_bool"] = flag

        elif state == "want_server":
            flag = (value == "yes")
            section["want_server"] = flag
            self._flags["want_server_bool"] = flag

        elif state == "task_length":
            section["task_length"]       = value
            section["heartbeat_timeout"] = _TIMEOUT_MAP[value]
            rec_tick = max(10, _TIMEOUT_MAP[value] // 10)
            section["heartbeat_tick"]    = float(rec_tick)

        elif state == "hb_tick":
            try:
                section["heartbeat_tick"] = max(5.0, float(value))
            except ValueError:
                pass

        elif state == "hb_db_path":
            if value:
                section["heartbeat_db"] = value
            else:
                section["heartbeat_db"] = str(Path.home() / ".cgfwork" / "heartbeat.db")

        elif state == "server_port":
            try:
                section["heartbeat_server_port"] = int(value)
            except ValueError:
                section["heartbeat_server_port"] = 9101

        else:
            section[field] = value

    # ---- summary & file write ----

    def _summary(self) -> str:
        i  = self.cfg["identity"]
        p  = self.cfg["permissions"]
        hb = self.cfg["heartbeat"]
        runner = f"是（每 {hb['heartbeat_tick']} s）" if hb["auto_heartbeat"] else "否"
        rows = [
            ("Profile",     i["name"]),
            ("使用场景",    i["use_case"]),
            ("命名空间",    i["namespace"]),
            ("持久记忆",    "是" if p["want_memory"] else "否"),
            ("文件写入",    p["allow_write"]),
            ("Shell 执行",  p["allow_exec"]),
            ("心跳超时",    f"{hb['heartbeat_timeout']} s"),
            ("后台 runner", runner),
            ("心跳 DB",     hb["heartbeat_db"] or "否"),
            ("Metrics 端口", str(hb["heartbeat_server_port"]) if hb["heartbeat_server_port"] else "否"),
        ]
        lines = ["📋 配置确认", ""]
        for k, v in rows:
            lines.append(f"{k:<12}: {v}")
        lines += ["", "回复 1 或 y 确认写入，其他取消。"]
        return "\n".join(lines)

    def _write_files(self) -> str:
        import sys
        if str(_ROOT) not in sys.path:
            sys.path.insert(0, str(_ROOT))
        try:
            import cgf_init as _ci
            profile_dir = _ci.write_profile(self.cfg)
            starter     = _ci.write_starter(self.cfg)
            name        = self.cfg["identity"]["name"]
            return (
                f"✅ Profile 已创建！\n\n"
                f"📁 profiles/{name}/\n"
                f"🚀 {starter.name}\n\n"
                f"在服务器上运行：\n  python {starter.name}"
            )
        except Exception as exc:
            return f"❌ 文件写入失败：{exc}"
