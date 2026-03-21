#!/usr/bin/env python3
"""
cgf_init.py — Interactive setup wizard for CGF (personal use)

Run:
    python cgf_init.py

The wizard asks a few plain-language questions and generates a ready-to-use
profile directory at ./profiles/<name>/ plus a starter script.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

# Allow running from repo root
_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


# ------------------------------------------------------------------ #
# Helpers                                                              #
# ------------------------------------------------------------------ #

def ask(prompt: str, default: str = "") -> str:
    display = f"{prompt} [{default}]: " if default else f"{prompt}: "
    try:
        answer = input(display).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        sys.exit(0)
    return answer if answer else default


def choose(prompt: str, options: list[str], default: str) -> str:
    opts = "/".join(f"[{o}]" if o == default else o for o in options)
    while True:
        raw = ask(f"{prompt} ({opts})", default)
        if raw in options:
            return raw
        print(f"  Please enter one of: {', '.join(options)}")


def banner(text: str) -> None:
    width = 60
    print()
    print("─" * width)
    print(f"  {text}")
    print("─" * width)


# ------------------------------------------------------------------ #
# Wizard                                                               #
# ------------------------------------------------------------------ #

def wizard() -> None:
    banner("CGF — Personal Setup Wizard")
    print("Answer a few questions to generate your governance profile.")
    print("Press Enter to accept the default shown in brackets.\n")

    # 1. Profile name
    name = ask("Profile name (used as the folder name)", "my-agent")
    name = name.replace(" ", "-").lower()

    # 2. Primary use-case
    print("\nWhat will you mainly use this agent for?")
    print("  1) Personal assistant / note-taking")
    print("  2) Local coding helper")
    print("  3) File & document management")
    print("  4) Ops / automation tasks")
    use_case = ask("Choice", "1")
    use_map = {"1": "assistant", "2": "coding", "3": "files", "4": "ops"}
    use_case_key = use_map.get(use_case, "assistant")

    # 3. Persistent memory?
    want_memory = choose("Enable persistent memory (remembers across sessions)?", ["yes", "no"], "yes") == "yes"

    # 4. Allow shell execution?
    allow_exec = choose("Allow shell/command execution?", ["ask", "never"], "ask")

    # 5. Allow file writes without confirmation?
    allow_write = choose("Allow file writes without confirmation?", ["yes", "ask"], "yes")

    # 6. Namespace
    namespace = ask("Memory namespace (keeps memories separate from other projects)", name)

    # ---------------------------------------------------------------- #
    # Build profile files                                               #
    # ---------------------------------------------------------------- #
    profile_dir = _ROOT / "profiles" / name
    profile_dir.mkdir(parents=True, exist_ok=True)

    # features.json
    features = {
        "layer": "base",
        "context": {"selection": True, "ranking": True, "pruning": True, "summarization": True},
        "memory": {"durable": want_memory, "ttl": want_memory, "eviction": want_memory, "max_records": 500},
        "semantic": {"enabled": False},
        "audit": {"enabled": True, "level": "minimal"},
    }
    (profile_dir / "features.json").write_text(json.dumps(features, indent=2), encoding="utf-8")

    # policy.json
    write_effect = "allow" if allow_write == "yes" else "require_approval"
    write_approval = "none" if allow_write == "yes" else "user"
    exec_effect = "require_approval" if allow_exec == "ask" else "deny"

    policy = {
        "profile": name,
        "default_effect": "allow",
        "rules": [
            {"capability": "read", "effect": "allow", "risk": "low"},
            {"capability": "write", "effect": write_effect, "approval_level": write_approval, "risk": "low", "postcheck": True},
            {"capability": "execute", "effect": exec_effect, "approval_level": "user", "risk": "medium", "postcheck": True},
            {"capability": "communicate", "effect": "allow", "risk": "low"},
        ],
    }
    (profile_dir / "policy.json").write_text(json.dumps(policy, indent=2), encoding="utf-8")

    # approval.json
    approval = {
        "profile": name,
        "levels": {
            "none": {"auto_approve": True},
            "user": {"auto_approve": False, "prompt": "Allow this action? [y/N]: "},
            "operator": {"auto_approve": False, "prompt": "Allow this action? [y/N]: "},
        },
    }
    (profile_dir / "approval.json").write_text(json.dumps(approval, indent=2), encoding="utf-8")

    # memory.json
    memory_cfg = {
        "profile": name,
        "default_namespace": namespace,
        "default_ttl_days": 90,
        "max_records": 500,
        "sensitivity_allowed": ["normal", "internal"],
    }
    (profile_dir / "memory.json").write_text(json.dumps(memory_cfg, indent=2), encoding="utf-8")

    # context.json
    context_cfg = {
        "profile": name,
        "max_context_tokens": 8000,
        "phases": ["understand", "plan", "respond"],
        "ranking_weights": {"recency": 0.4, "relevance": 0.4, "priority": 0.2},
    }
    (profile_dir / "context.json").write_text(json.dumps(context_cfg, indent=2), encoding="utf-8")

    # README.md
    readme_lines = [
        f"# {name} profile\n",
        "Generated by `cgf_init.py`.\n",
        "## Settings\n",
        f"- **Use case**: {use_case_key}",
        f"- **Persistent memory**: {'yes' if want_memory else 'no'}",
        f"- **Shell execution**: {allow_exec}",
        f"- **File writes**: {allow_write}",
        f"- **Memory namespace**: `{namespace}`",
        "- **Default policy**: allow + warn (unknown capabilities are allowed with a warning)\n",
        "## Quick start\n",
        "```python",
        "from simple_agent import SimpleAgent",
        f'agent = SimpleAgent(profile_dir="profiles/{name}")',
        "result = agent.run(\"Read workspace/readme.md\", capability=\"read\")",
        "print(result)",
        "```",
    ]
    (profile_dir / "README.md").write_text("\n".join(readme_lines), encoding="utf-8")

    # ---------------------------------------------------------------- #
    # Starter script                                                    #
    # ---------------------------------------------------------------- #
    starter = _ROOT / f"start_{name}.py"
    starter_code = f'''#!/usr/bin/env python3
"""Starter script for the '{name}' CGF agent — generated by cgf_init.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from simple_agent import SimpleAgent

agent = SimpleAgent(profile_dir="profiles/{name}")

print("Agent summary:", agent.summary())

# Example: store a memory
agent.remember("I prefer concise answers.", tags=["style"])

# Example: run a governed action
result = agent.run("Read a file", capability="read", action="read_file")
print("Result:", result["status"], "| warning:", result.get("warning"))

# Example: recall a memory
hits = agent.recall("concise")
for h in hits:
    print("Memory:", h.content)
'''
    starter.write_text(starter_code, encoding="utf-8")

    # ---------------------------------------------------------------- #
    # Done                                                               #
    # ---------------------------------------------------------------- #
    banner("Profile created successfully!")
    print(f"  Profile directory : profiles/{name}/")
    print(f"  Starter script    : start_{name}.py")
    print()
    print("Next steps:")
    print(f"  python start_{name}.py")
    print()


if __name__ == "__main__":
    wizard()
