#!/usr/bin/env python3
"""
cgf_init.py — Interactive setup wizard for CGF-CLAW Framework
==============================================================

Run directly after cloning:

    python cgf_init.py

Or, if installed via pip:

    cgf-init

The wizard guides you through four sections:

  1. Profile identity  — name, use-case
  2. Permissions       — memory, file writes, shell execution
  3. Heartbeat         — timeouts, background runner, persistence
  4. 飞书集成          — bot 配置、告警 chat_id
  5. Advanced          — DB paths, metrics server

Outputs
-------
  profiles/<name>/
      features.json
      policy.json
      approval.json
      memory.json
      context.json
      runtime.json   ← new: heartbeat + runtime settings
      README.md

  start_<name>.py    ← ready-to-run starter script
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from textwrap import dedent

_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

# ── ANSI colours (disabled when not a tty or on plain Windows) ────────────────
_USE_COLOR = sys.stdout.isatty() and not (os.name == "nt" and "WT_SESSION" not in os.environ)


def _c(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m" if _USE_COLOR else text


def cyan(t: str) -> str:   return _c("36", t)
def green(t: str) -> str:  return _c("32", t)
def yellow(t: str) -> str: return _c("33", t)
def bold(t: str) -> str:   return _c("1",  t)
def dim(t: str) -> str:    return _c("2",  t)


# ── Low-level input helpers ────────────────────────────────────────────────────

def _read(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        sys.exit(0)


def ask(prompt: str, default: str = "") -> str:
    """Free-text question with an optional bracketed default."""
    hint = dim(f" [{default}]") if default else ""
    raw = _read(f"  {cyan('?')} {prompt}{hint}: ")
    return raw if raw else default


def choose(
    prompt: str,
    options: list[str],
    default: str,
    descriptions: dict[str, str] | None = None,
) -> str:
    """Numbered menu — returns the selected option string."""
    print(f"\n  {cyan('?')} {prompt}")
    for i, opt in enumerate(options, 1):
        marker = green("▶") if opt == default else " "
        desc   = dim(f"  — {descriptions[opt]}") if descriptions and opt in descriptions else ""
        print(f"    {marker} {bold(str(i))}) {opt}{desc}")
    while True:
        raw = _read(f"  {dim('Enter number')} [{options.index(default) + 1}]: ")
        if raw == "":
            return default
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            return options[int(raw) - 1]
        print(f"  {yellow('!')} Please enter a number between 1 and {len(options)}.")


def confirm(prompt: str, default: bool = True) -> bool:
    hint = dim(" [Y/n]" if default else " [y/N]")
    raw  = _read(f"  {cyan('?')} {prompt}{hint}: ").lower()
    return default if raw == "" else raw in ("y", "yes")


def section(title: str) -> None:
    print()
    print(dim("─" * 58))
    print(f"  {bold(title)}")
    print(dim("─" * 58))


def info(msg: str) -> None:
    print(f"  {dim(msg)}")


# ── Wizard sections ────────────────────────────────────────────────────────────

def section_identity() -> dict:
    section("① Profile identity")
    info("A profile is a folder that holds all settings for one agent instance.")
    print()

    name      = ask("Profile name (becomes the folder name)", "my-agent").replace(" ", "-").lower()
    use_case  = choose(
        "Primary use-case",
        options=["assistant", "coding", "files", "ops"],
        default="assistant",
        descriptions={
            "assistant": "Personal notes, Q&A, daily tasks",
            "coding":    "Local code generation & review",
            "files":     "Document management & search",
            "ops":       "Automation, shell, pipelines",
        },
    )
    namespace = ask("Memory namespace (isolates memories per project)", name)
    return {"name": name, "use_case": use_case, "namespace": namespace}


def section_permissions(use_case: str) -> dict:
    section("② Permissions & policy")
    info("Controls what the agent may do without asking you first.")
    print()

    want_memory = confirm("Enable persistent memory (remembers across sessions)?", default=True)

    write_default = "allow" if use_case in ("files", "ops") else "ask"
    allow_write   = choose(
        "File writes",
        options=["allow", "ask", "deny"],
        default=write_default,
        descriptions={
            "allow": "Write files without confirmation",
            "ask":   "Prompt before each write",
            "deny":  "Block all file writes",
        },
    )

    exec_default = "ask" if use_case == "ops" else "deny"
    allow_exec   = choose(
        "Shell / command execution",
        options=["ask", "deny"],
        default=exec_default,
        descriptions={
            "ask":  "Prompt before running any command",
            "deny": "Never allow shell execution",
        },
    )

    return {"want_memory": want_memory, "allow_write": allow_write, "allow_exec": allow_exec}


def section_heartbeat(use_case: str) -> dict:
    section("③ Heartbeat & runtime")
    info("Tracks session liveness; alerts when a task stalls or hangs.")
    print()

    task_length = choose(
        "Typical task duration",
        options=["short", "medium", "long"],
        default="medium" if use_case != "ops" else "long",
        descriptions={
            "short":  "< 1 min  → timeout 120 s",
            "medium": "1–5 min  → timeout 300 s",
            "long":   "> 5 min  → timeout 900 s",
        },
    )
    timeout_map       = {"short": 120, "medium": 300, "long": 900}
    heartbeat_timeout = timeout_map[task_length]

    auto_heartbeat = confirm(
        "Enable background heartbeat runner? " + dim("(recommended for medium/long tasks)"),
        default=(task_length != "short"),
    )

    heartbeat_tick = float(max(10, heartbeat_timeout // 10))
    if auto_heartbeat:
        raw = ask("Runner tick interval in seconds", default=str(int(heartbeat_tick)))
        try:
            heartbeat_tick = max(5.0, float(raw))
        except ValueError:
            pass  # keep computed default

    want_hb_db   = confirm(
        "Persist heartbeat history to SQLite? " + dim("(enables session timeline queries)"),
        default=False,
    )
    heartbeat_db: str | None = None
    if want_hb_db:
        heartbeat_db = ask("Heartbeat DB path", str(Path.home() / ".cgfwork" / "heartbeat.db"))

    want_server = confirm(
        "Start embedded metrics HTTP server? " + dim("(exposes /health and /metrics)"),
        default=False,
    )
    heartbeat_server_port: int | None = None
    if want_server:
        raw = ask("Metrics server port", "9101")
        try:
            heartbeat_server_port = int(raw)
        except ValueError:
            heartbeat_server_port = 9101

    return {
        "task_length":           task_length,
        "heartbeat_timeout":     heartbeat_timeout,
        "auto_heartbeat":        auto_heartbeat,
        "heartbeat_tick":        heartbeat_tick,
        "heartbeat_db":          heartbeat_db,
        "heartbeat_server_port": heartbeat_server_port,
    }



def section_notifications() -> dict:
    section("④ 通知渠道（可选，可多选）")
    info("配置后，心跳告警和审批请求将推送到对应渠道。")
    info("全部跳过则不启用任何通知，稍后可在 runtime.json 中手动补充。")
    print()

    channels: dict = {}

    # ── Feishu ──────────────────────────────────────────────────────────
    if confirm("启用飞书（Feishu / Lark）机器人？", default=False):
        print()
        info("飞书机器人既能收告警，也能通过对话完成配置向导。")
        channels["feishu"] = {
            "enabled":            True,
            "app_id":             ask("App ID",             "cli_xxxxxxxxxxxxxxxx"),
            "app_secret":         ask("App Secret",         ""),
            "alert_chat_id":      ask("告警 Chat ID",       ""),
            "verification_token": ask("Verification Token", ""),
            "bot_port":           int(ask("Bot webhook 端口", "8080") or "8080"),
            "notify_on_complete": confirm("任务完成后推送通知？", default=False),
        }

    # ── Slack ────────────────────────────────────────────────────────────
    if confirm("启用 Slack 机器人？", default=False):
        print()
        channels["slack"] = {
            "enabled":         True,
            "token":           ask("Bot OAuth Token (xoxb-…)", ""),
            "destination":     ask("默认频道 (#channel 或 U…)",  "#cgf-alerts"),
            "signing_secret":  ask("Signing Secret（可选）",     ""),
            "bot_port":        int(ask("Bot webhook 端口", "8081") or "8081"),
        }

    # ── Telegram ─────────────────────────────────────────────────────────
    if confirm("启用 Telegram 机器人？", default=False):
        print()
        channels["telegram"] = {
            "enabled":     True,
            "token":       ask("Bot Token (123:ABC…)", ""),
            "destination": ask("默认 chat_id",          ""),
            "bot_port":    int(ask("Bot webhook 端口", "8082") or "8082"),
        }

    # ── DingTalk ─────────────────────────────────────────────────────────
    if confirm("启用钉钉（DingTalk）自定义机器人？", default=False):
        print()
        channels["dingtalk"] = {
            "enabled":  True,
            "webhook":  ask("Webhook URL", "https://oapi.dingtalk.com/robot/send?access_token=xxx"),
            "secret":   ask("签名 Secret（可选）", ""),
        }

    # ── Generic Webhook ──────────────────────────────────────────────────
    if confirm("启用通用 Webhook（Discord / Teams / 自定义）？", default=False):
        print()
        channels["webhook"] = {
            "enabled": True,
            "url":     ask("Webhook URL", ""),
            "headers": ask("额外请求头（JSON，可留空）", ""),
            "template": ask('Payload 模板（JSON，{text} 为消息占位，可留空）', ""),
        }

    return channels


def section_advanced() -> dict:
    section("⑤ Advanced (optional)")
    info("Leave blank to accept the default shown.")
    print()

    default_mem_db = str(Path.home() / ".cgfwork" / "memory.db")
    raw = ask("Memory DB path", default_mem_db)
    memory_db = None if raw == default_mem_db else raw
    return {"memory_db": memory_db}


# ── File writers ───────────────────────────────────────────────────────────────

def _write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def write_profile(cfg: dict) -> Path:
    name      = cfg["identity"]["name"]
    namespace = cfg["identity"]["namespace"]
    perms     = cfg["permissions"]
    hb        = cfg["heartbeat"]
    adv       = cfg["advanced"]

    profile_dir = (_ROOT / "profiles" / name).resolve()
    _profiles_root = (_ROOT / "profiles").resolve()
    # Use Path.is_relative_to() (Python 3.9+) which operates on the
    # *resolved* paths — symlinks cannot bypass this check.
    try:
        _safe = profile_dir.is_relative_to(_profiles_root)
    except AttributeError:
        # Python < 3.9 fallback: compare resolved string representations.
        # The trailing os.sep prevents "/profiles/evil-../sibling" from
        # matching "/profiles/e" via a bare startswith.
        import os as _os
        _safe = str(profile_dir).startswith(str(_profiles_root) + _os.sep)
    if not _safe:
        raise ValueError(
            f"Profile name '{name}' resolves outside the profiles directory. "
            "Use only letters, digits, hyphens, and underscores."
        )
    profile_dir.mkdir(parents=True, exist_ok=True)

    # features.json
    _write_json(profile_dir / "features.json", {
        "layer":   "base",
        "context": {"selection": True, "ranking": True, "pruning": True, "summarization": True},
        "memory":  {
            "durable": perms["want_memory"], "ttl": perms["want_memory"],
            "eviction": perms["want_memory"], "max_records": 500,
        },
        "semantic": {"enabled": False},
        "audit":    {"enabled": True, "level": "minimal"},
    })

    # policy.json
    write_effect   = {"allow": "allow",   "ask": "require_approval", "deny": "deny"}[perms["allow_write"]]
    write_approval = {"allow": "none",    "ask": "user",             "deny": "none"}[perms["allow_write"]]
    exec_effect    = {"ask": "require_approval", "deny": "deny"}[perms["allow_exec"]]
    _write_json(profile_dir / "policy.json", {
        "profile": name, "default_effect": "allow",
        "rules": [
            {"capability": "read",        "effect": "allow",       "risk": "low"},
            {"capability": "write",       "effect": write_effect,  "approval_level": write_approval, "risk": "low",    "postcheck": True},
            {"capability": "execute",     "effect": exec_effect,   "approval_level": "user",         "risk": "medium", "postcheck": True},
            {"capability": "communicate", "effect": "allow",       "risk": "low"},
        ],
    })

    # approval.json
    _write_json(profile_dir / "approval.json", {
        "profile": name,
        "levels": {
            "none":     {"auto_approve": True},
            "user":     {"auto_approve": False, "prompt": "Allow this action? [y/N]: "},
            "operator": {"auto_approve": False, "prompt": "Allow this action? [y/N]: "},
        },
    })

    # memory.json
    _write_json(profile_dir / "memory.json", {
        "profile":           name,
        "default_namespace": namespace,
        "default_ttl_days":  90,
        "max_records":       500,
        "sensitivity_allowed": ["normal", "internal"],
    })

    # context.json
    _write_json(profile_dir / "context.json", {
        "profile":            name,
        "max_context_tokens": 8000,
        "phases":             ["understand", "plan", "respond"],
        "ranking_weights":    {"recency": 0.4, "relevance": 0.4, "priority": 0.2},
    })

    # runtime.json  ← new: consumed by SimpleAgent at __init__ time
    runtime: dict = {
        "profile":           name,
        "heartbeat_timeout": hb["heartbeat_timeout"],
        "auto_heartbeat":    hb["auto_heartbeat"],
        "heartbeat_tick":    hb["heartbeat_tick"],
    }
    if hb["heartbeat_db"]:
        runtime["heartbeat_db"] = hb["heartbeat_db"]
    if hb["heartbeat_server_port"]:
        runtime["heartbeat_server_port"] = hb["heartbeat_server_port"]
    if adv["memory_db"]:
        runtime["memory_db"] = adv["memory_db"]
    # notifications → stored as runtime["notifications"][channel] = {...}
    # runtime.json is ALWAYS written so that SimpleAgent._load_runtime_config()
    # can pick up heartbeat_timeout, auto_heartbeat, heartbeat_tick, etc.
    # Previously it was only written when notifications were configured, which
    # caused all runtime settings to be silently lost in the common case.
    notifs = cfg.get("notifications", {})
    if notifs:
        runtime["notifications"] = {
            ch: cfg_block
            for ch, cfg_block in notifs.items()
            if isinstance(cfg_block, dict) and cfg_block.get("enabled")
        }
    _write_json(profile_dir / "runtime.json", runtime)

    # README.md
    runner_val = (
        f"enabled — tick every {hb['heartbeat_tick']} s"
        if hb["auto_heartbeat"] else "disabled"
    )
    metrics_val = f"port {hb['heartbeat_server_port']}" if hb["heartbeat_server_port"] else "disabled"
    readme = dedent(f"""\
        # {name}

        Generated by `cgf_init.py`.

        ## Configuration summary

        | Setting | Value |
        |---------|-------|
        | Use case | {cfg["identity"]["use_case"]} |
        | Persistent memory | {"yes" if perms["want_memory"] else "no"} |
        | File writes | {perms["allow_write"]} |
        | Shell execution | {perms["allow_exec"]} |
        | Memory namespace | `{namespace}` |
        | Heartbeat timeout | {hb["heartbeat_timeout"]} s ({hb["task_length"]} tasks) |
        | Background runner | {runner_val} |
        | Heartbeat DB | {hb["heartbeat_db"] or "in-memory only"} |
        | Metrics server | {metrics_val} |

        ## Quick start

        ```python
        from simple_agent import SimpleAgent

        # runtime.json is loaded automatically from this profile directory
        agent = SimpleAgent(profile_dir="profiles/{name}")
        result = agent.run("Read workspace/readme.md", capability="read")
        print(result)
        ```

        ## Files in this profile

        | File | Purpose |
        |------|---------|
        | `features.json` | Feature flags (memory, audit, context) |
        | `policy.json` | Capability allow/deny rules |
        | `approval.json` | Approval-level prompts |
        | `memory.json` | Memory store settings |
        | `context.json` | Context window tuning |
        | `runtime.json` | Heartbeat & runtime parameters |
        | — feishu section — | Feishu bot / alert config (inside runtime.json) |
    """)
    (profile_dir / "README.md").write_text(readme, encoding="utf-8")

    return profile_dir


def write_starter(cfg: dict) -> Path:
    name = cfg["identity"]["name"]
    hb   = cfg["heartbeat"]

    hb_comments = ""
    if hb["auto_heartbeat"]:
        hb_comments += f"\n# Background runner is active — pinging every {hb['heartbeat_tick']} s\n"
    if hb["heartbeat_server_port"]:
        hb_comments += f"# Metrics available at http://127.0.0.1:{hb['heartbeat_server_port']}/health\n"

    starter = _ROOT / f"start_{name}.py"
    starter.write_text(dedent(f"""\
        #!/usr/bin/env python3
        \"\"\"Starter script for the '{name}' CGF agent — generated by cgf_init.py\"\"\"
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parent))

        from simple_agent import SimpleAgent

        # All runtime settings (heartbeat_timeout, auto_heartbeat, heartbeat_tick, ...)
        # are loaded automatically from profiles/{name}/runtime.json
        agent = SimpleAgent(profile_dir="profiles/{name}")
        {hb_comments}
        print("Agent ready. Summary:", agent.summary())

        # ── Store a memory ────────────────────────────────────────────────────
        agent.remember("I prefer concise answers.", tags=["style"])

        # ── Run a governed action ─────────────────────────────────────────────
        result = agent.run("Read a file", capability="read", action="read_file")
        print("Result:", result["status"], "| warning:", result.get("warning"))

        # ── Recall memories ───────────────────────────────────────────────────
        for hit in agent.recall("concise"):
            print("Memory:", hit.content)
    """), encoding="utf-8")
    return starter


# ── Entry point ────────────────────────────────────────────────────────────────

def main() -> None:
    print()
    print(bold("  CGF-CLAW Framework — Setup Wizard"))
    print(dim("  Press Enter to accept the default shown in brackets."))
    print(dim("  Ctrl-C at any time to quit without writing any files."))

    cfg: dict = {
        "identity":    section_identity(),
        "permissions": None,
        "heartbeat":   None,
        "notifications": None,
        "advanced":    None,
    }
    cfg["permissions"] = section_permissions(cfg["identity"]["use_case"])
    cfg["heartbeat"]   = section_heartbeat(cfg["identity"]["use_case"])
    cfg["notifications"] = section_notifications()
    cfg["advanced"]    = section_advanced()

    # Review & confirm
    name = cfg["identity"]["name"]
    section("⑥ Review & confirm")
    print(f"\n  Will write: {bold(f'profiles/{name}/')}  and  {bold(f'start_{name}.py')}")
    print()
    if not confirm("Write these files?", default=True):
        print(dim("\n  Aborted — no files written.\n"))
        sys.exit(0)

    profile_dir = write_profile(cfg)
    starter     = write_starter(cfg)

    # Done
    section("✔  Setup complete!")
    print(f"\n  {green('✔')} Profile  →  {green(str(profile_dir.relative_to(_ROOT)))}/")
    print(f"  {green('✔')} Starter  →  {green(starter.name)}")
    print()
    print("  Run your agent:")
    print(f"    {cyan('python')} {starter.name}")
    print()
    hb = cfg["heartbeat"]
    if not hb["auto_heartbeat"] and hb["task_length"] != "short":
        print(f"  {yellow('Tip:')} For tasks longer than ~{hb['heartbeat_timeout']} s, enable auto_heartbeat")
        print(f"       in {bold(f'profiles/{name}/runtime.json')}")
        print()


if __name__ == "__main__":
    main()
