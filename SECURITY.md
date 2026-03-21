# Security Policy

## Supported versions

| Version | Supported |
|---|---|
| 0.1.x | ✓ |

## Threat model

CGF assumes:
- A **partially trusted** model runtime
- **Trusted** local policy files (on-disk JSON)
- **Potentially untrusted** task inputs, tool outputs, and memory content

Primary threat categories covered in `docs/security/`:

- **Tool injection** — untrusted input manipulating tool calls
- **Prompt/context poisoning** — injecting adversarial content through context items
- **Memory poisoning** — corrupting or exfiltrating stored memory records
- **Unsafe fallback** — degraded operation bypassing governance rules

See `docs/security/threat_model.md` for the full model.

## Reporting a vulnerability

**Do not open a public GitHub issue for security vulnerabilities.**

Please report security issues privately:
- Use [GitHub's private vulnerability reporting](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing/privately-reporting-a-security-vulnerability) for this repository, or
- Email the maintainers directly at s18559584661@gmail.com

Include:
- Description of the vulnerability
- Steps to reproduce
- Potential impact
- Suggested fix if you have one

You can expect an acknowledgement within 72 hours and a patch or mitigation plan within 14 days for confirmed issues.
