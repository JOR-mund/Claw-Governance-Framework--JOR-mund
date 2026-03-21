# Contributing to CGF

Thank you for your interest in contributing to the Claw Governance Framework.

## Getting started

```bash
git clone https://github.com/JOR-mund/cgf-claw-framework.git
cd cgf-claw-framework
python -m unittest discover -s tests -v
```

No third-party dependencies are required for the core layer.

## Branching

- `main` — stable, releasable state
- Feature branches: `feature/<short-description>`
- Bug fixes: `fix/<short-description>`

## Making changes

1. Fork the repository and create a branch from `main`.
2. Keep changes focused — one concern per pull request.
3. Add or update tests in `tests/` to cover your change.
4. Ensure all tests pass: `python -m unittest discover -s tests -v`
5. Update relevant documentation in `docs/`, `spec/`, or `core/docs/` if the change affects public interfaces or behavior.

## Pull request checklist

- [ ] Tests pass locally
- [ ] New behavior is covered by tests
- [ ] Docs updated where needed
- [ ] No `__pycache__` or `.pyc` files committed
- [ ] PR description explains *what* changed and *why*

## Code style

- Python 3.10+, standard library only in `core/`
- Use `from __future__ import annotations` in all modules
- Type hints on all public functions
- Docstrings on public classes and methods

## Reporting issues

Open a GitHub issue with:
- A clear title
- Steps to reproduce (if a bug)
- Expected vs actual behavior
- Python version and OS

## Adapter contributions

If you are adding support for a new Claw host, create a new folder under `adapters/` following the pattern in `adapters/openclaw/`. Read `spec/adapter_contract.md` and `core/docs/adapter_contract.md` before starting.

## Security issues

Do not open a public issue for security vulnerabilities. Email the maintainers directly or use GitHub's private vulnerability reporting.
