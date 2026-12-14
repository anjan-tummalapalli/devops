# Contributing Guidelines

Thanks for contributing! This repo is a reference DevOps toolchain —
keep changes consistent, secure, and easy to review.

## Code Style & Line Length

- **Max 80 characters per line** for code and config files
  (`*.py`, `*.sh`, `*.yml`, `*.yaml`, `*.tf`). Enforced via
  `.editorconfig` (`max_line_length = 80`).
- Python: format with `black -l 80`; keep imports sorted, no unused
  imports (`ruff check scripts/python/`).
- Shell: `bash -n` must pass; follow `set -euo pipefail`, `getopts`
  for flags, and the existing colored-logging style in `scripts/bash/`.
- Terraform/OpenTofu: `terraform fmt` (or `tofu fmt`) must be clean;
  run `terraform validate` in `opentofu/terraform/` before pushing.
- YAML: 2-space indent, no tabs; validate with
  `python3 scripts/python/validate_manifests.py` or `make validate-yaml`.

### Documented exceptions (do not wrap these)

Some lines legitimately exceed 80 chars because they are unbreakable
single values — splitting them changes semantics:

- ARNs, URLs, and fully-qualified resource names
- GitHub Actions `${{ }}` expressions and single-line `run:` commands
- Docker Compose volume mounts and connection strings
- Markdown tables (cells cannot wrap without breaking rendering)
- `.properties` / INI-style files (no line-continuation support)

When in doubt, prefer a short comment or a local variable over a
>80-char line.

## Security Rules (non-negotiable)

- **Never commit secrets** — no passwords, tokens, private keys, or
  `.env` files. `.env.example` contains placeholders only. Gitleaks
  runs in CI and pre-commit.
- **Least-privilege `GITHUB_TOKEN`** — keep workflow `permissions:`
  minimal (`contents: read` default; `id-token: write` and
  `packages: write` only on the jobs that need them).
- **No long-lived AWS keys in CI** — use OIDC
  (`aws-actions/configure-aws-credentials` + `role-to-assume`). The
  bootstrap script is `scripts/bash/aws-oidc-setup.sh`.
- **Gate deployments** — AWS deploy jobs must stay behind
  `vars.ENABLE_AWS_DEPLOY == 'true'` + `main` push or manual
  `workflow_dispatch deploy=true`, under a protected GitHub
  `environment:`.
- **Pin actions to major versions** (`uses: owner/action@vN`) and
  keep them current — Dependabot opens weekly update PRs.
- **No `pull_request_target` with code execution** — workflows that
  check out PR code must use `pull_request` so fork PRs get no
  secrets or write tokens.
- **Hardened containers** — keep `USER` non-root, `readOnlyRootFilesystem`,
  dropped capabilities, and `seccompProfile` in Docker/Kubernetes
  manifests. Trivy, Checkov, TFLint, and Hadolint enforce this in CI.
- **Report vulnerabilities privately** via GitHub Security Advisories
  (see `.github/ISSUE_TEMPLATE/config.yml`).

## Readability

- Comments explain **why**, not what — match the existing terse
  header-comment style in `k8s/` and `opentofu/terraform/`.
- Prefer small, single-purpose scripts; reuse helpers in
  `scripts/bash/`/`scripts/python/` instead of duplicating logic.
- Keep `README.md` in sync: update the structure tree, tools table,
  and relevant section whenever you add/move/rename files or change
  pipeline behavior.
- Commit messages: imperative mood, concise subject line, body
  explaining the *why*. Conventional-commit prefixes (`feat:`, `fix:`,
  `chore:`) are welcome but not required.

## Before Opening a PR

```bash
make fmt          # terraform fmt
make validate-yaml
pre-commit run --all-files   # if installed
bash -n scripts/bash/*.sh
python3 -m py_compile scripts/python/*.py
```
