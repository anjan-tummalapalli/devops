# Universal GitHub CI/CD Pipeline

A **platform-independent** GitHub Actions CI/CD workflow ([`.github/workflows/CI-CD pipeline.yml`](.github/workflows/CI-CD%20pipeline.yml)) that **supports all active build types** across Linux and Windows runners. It triggers on pushes and pull requests to `main`/`master`/`develop`, plus manual `workflow_dispatch` (with an optional `deploy` flag and a `language` dropdown to force a specific app type instead of auto-detection). It automatically detects the language/framework in any repository, runs builds and tests on the appropriate runner (`ubuntu-latest` or `windows-latest`), builds and pushes Docker images to Amazon ECR and GitHub Container Registry (GHCR), and deploys to Amazon EKS (with ECS and EC2 deployment jobs also included).

## Repository Structure

```text
.
├── .github/
│   ├── CODEOWNERS                  # Default code owners for reviews
│   ├── renovate.yml                 # Scheduled Renovate dependency updates
│   ├── labeler.yml                 # Path-based PR labels
│   ├── pull_request_template.md    # PR template
│   ├── ISSUE_TEMPLATE/             # Bug report, feature request, config
│   └── workflows/
│       ├── CI-CD pipeline.yml       # Main polyglot CI/CD + ECR/EKS/ECS/EC2/GHCR + canary + email alerts
│       ├── security-scan.yml        # Hadolint, Trivy, Gitleaks, dep-review, TFLint, Checkov
│       ├── renovate.yml             # Weekly Renovate dependency update PRs
│       ├── stale.yml                # Auto-close inactive issues/PRs
│       └── label.yml                # Applies path-based labels to PRs
├── .pre-commit-config.yaml
├── trivy/.trivyignore             # Accepted-risk suppressions for Trivy IaC scans (AVD-AWS-0104 egress)
├── .gitignore / .gitattributes / .editorconfig / .envrc
├── config/.env.example            # Local env template (copy to .env)
├── LICENSE / CODE_OF_CONDUCT.md / CONTRIBUTING.md
├── Makefile                       # Local dev tasks (up/down/k8s/tf/skaffold)
├── docker/                        # Container assets
│   ├── app.Dockerfile             # Hardened non-root container build
│   ├── app.Dockerfile.dockerignore
│   └── docker-compose.yml         # App, PostgreSQL 19, Prometheus, Loki, Grafana, Tempo, Blackbox, OTel, Splunk + UF
├── sonar/sonar-project.properties # SonarCloud / SonarQube configuration
├── kind/cluster.yaml              # Local kind cluster config
├── scripts/                       # Automation scripts
│   ├── bash/                      # Shell scripts (getopts, set -euo pipefail)
│   │   ├── kind-cluster.sh        # kind cluster lifecycle helper
│   │   ├── health-check.sh        # probe /healthz /readyz with retries
│   │   ├── ssl-cert-check.sh      # TLS certificate expiry checks
│   │   ├── disk-cleanup.sh        # reclaim disk on EC2/CI runners
│   │   ├── k8s-validate.sh        # dry-run validate k8s/ manifests
│   │   ├── pod-debug.sh           # collect pod/deploy diagnostics -> tarball
│   │   ├── deploy-rollback.sh     # kubectl rollout status/undo/restart/history
│   │   ├── aws-oidc-setup.sh      # bootstrap GitHub OIDC + IAM role + ECR
│   │   ├── ec2-deploy.sh          # manual S3+SSM deploy to EC2
│   │   ├── aws-cost-report.sh     # AWS Cost Explorer spend report
│   │   ├── aws-cost-optimization.sh # cost-waste findings (aws cli)
│   │   ├── preflight.sh           # toolchain + AWS creds + cluster checks
│   │   ├── docker-cleanup.sh      # docker system prune (dry-run default)
│   │   ├── wait-for.sh            # wait on rollout/pod/http endpoint
│   │   ├── argocd-sync.sh         # argocd app sync + health wait
│   │   ├── sign-image.sh          # cosign sign/verify (key or keyless)
│   │   ├── istio-mesh.sh          # istioctl lifecycle: install/inject/status/dashboard
│   │   └── backup-postgres.sh     # pg_dump -> S3 with retention
│   └── python/                    # Python scripts (argparse, logging)
│       ├── validate_manifests.py  # YAML/K8s manifest linter (pyyaml)
│       ├── notify_failure.py      # SMTP failure alert (smtplib)
│       ├── splunk_hec_shipper.py  # ship NDJSON logs to Splunk HEC
│       ├── splunk_index_cleanup.py # audit/purge Splunk indexes (REST API)
│       ├── aws_inventory.py       # multi-service AWS inventory (boto3)
│       ├── cloudwatch_alarms.py   # CW alarm triage + SNS notify (boto3)
│       ├── cw_logs_insights.py    # CloudWatch Logs Insights (boto3)
│       ├── ec2_ssm_run.py         # run commands on EC2 via SSM (boto3)
│       ├── aws_cost_optimizer.py  # cost findings + CE rightsizing (boto3)
│       ├── yaml_edit.py           # get/set/delete YAML via dot-paths
│       ├── k8s_edit.py            # read/patch live K8s objects (kubectl)
│       ├── k8s_manifest.py        # scaffold K8s manifests (pyyaml)
│       ├── release_notes.py       # PDF release-notes report between git tags
│       ├── k8s_top.py             # pod CPU/mem usage via kubectl top
│       ├── aws_security_findings.py # security findings: Security Hub/GuardDuty/Inspector/TA
│       ├── s3_policy_audit.py     # S3 public-exposure audit (boto3)
│       ├── tf_plan_summary.py     # terraform plan JSON/text summarizer
│       ├── cert_expiry.py         # TLS cert days-to-expiry checker
│       ├── istio_mesh_status.py   # mesh coverage: istiod, injection, sidecars
│       └── requirements.txt       # Python deps (pyyaml>=6.0.4, boto3/botocore>=1.44.23, ruamel.yaml>=0.19.1, matplotlib, reportlab)
├── renovate.json                   # Renovate config (grouped updates per ecosystem)
├── backstage/                      # Backstage developer portal config + catalog
│   ├── app-config.yaml             #   portal config (auth, catalog, techdocs)
│   └── catalog-info.yaml           #   Software Catalog entities (Component + API)
├── k8s/                           # Production EKS manifests + skaffold.yaml
│   │                               #   (RBAC, Config, Deploy, Service, Ingress, HPA/PDB, NetPol)
│   └── addons/                    # cert-manager, external-dns, KEDA, Flagger, Istio, Velero, OpenCost
├── helm/my-app/                     # Helm chart (Chart.yaml, values.yaml)
├── gitops/argocd-application.yaml   # Argo CD GitOps Application
├── policies/                        # Kyverno ClusterPolicy & External Secrets Operator
├── opentofu/                        # OpenTofu/Terraform configs + atlantis.yaml
├── opentofu/atlantis.yaml          # Atlantis PR-based terraform automation
│                                   #   (NOTE: Atlantis requires this file at repo root)
├── ansible/                       # Ansible inventory example + EC2 provisioning playbook
├── packer/app.pkr.hcl             # Packer AMI build (AL2023 + Docker + Node.js)
├── monitoring/                      # Prometheus, alerts, Alertmanager, Grafana, Loki, Tempo, Blackbox, OTel, Splunk
│   ├── prometheus.yml               #   scrape config (app + blackbox probes) + alerting -> alertmanager:9093
│   ├── alert-rules.yml              #   Prometheus alert rules (AppInstanceDown, HighMemoryUsage)
│   ├── slo-rules.yml                #   SLO recording rules + error-budget burn alerts
│   ├── alertmanager.yml             #   alert routing (critical/warning receivers)
│   ├── loki-config.yaml             #   Loki single-binary config (30d retention)
│   ├── tempo-config.yaml            #   Tempo trace store (OTLP 4317/4318, query :3200)
│   ├── blackbox.yml                 #   blackbox-exporter probe modules
│   ├── grafana/provisioning/        #   datasource provisioning (Prometheus + Loki + Tempo)
│   ├── otel-collector-config.yaml   #   OTLP collector config (traces -> Tempo)
│   └── splunk/                      #   Splunk indexes/props/inputs/outputs conf
└── tests/load/k6-smoke-test.js      # k6 smoke & load test
```

## Key Highlights

- **Platform-Independent Builds**: Dynamically selects `ubuntu-latest` or `windows-latest` per detected project via the matrix `os` field, supporting single-stack and multi-stack repositories seamlessly.
- **Supports All Active Build Types**: Automatically detects and builds Java (Maven & Gradle, with `mvnw`/`gradlew` wrapper support and dependency caching), Rust (`Cargo.toml` with `cargo` + `rust-cache`), .NET / Windows (`*.sln`, `*.csproj`, `*.fsproj`, `*.vbproj`), Windows native C/C++ (MSBuild `*.vcxproj`), Node.js (`npm`, `yarn`, `pnpm`), Python (incl. `Pipfile`/`requirements-dev.txt`), Go, and Docker.
- **Container & Kubernetes Delivery**: Builds Docker images, pushes to Amazon ECR, and rolls out updates to Amazon EKS (with ECS and EC2 deployment jobs also included).
- **Failure Email Alerts**: Automatically sends an SMTP email notification (`notify-failure`) with run details and per-job statuses if any build or deployment job fails.

## Recent Updates

- **Istio scenario tooling (Dec 2026)**: `scripts/bash/istio-mesh.sh` (install/inject/uninject/analyze/verify/dashboard/uninstall), `scripts/python/istio_mesh_status.py` (istiod health + sidecar coverage), and `k8s/addons/istio/authorization-policy.yaml` zero-trust example (ALLOW ingress-gateway + same-namespace SA principals).
- **Observability gaps closed (Dec 2026)**: added **Tempo** `2.10.11` trace backend (OTel collector now exports traces via OTLP → Tempo; Grafana Tempo datasource provisioned), **blackbox-exporter** `v0.30.0` with `http_2xx` probes of `/healthz` + `/readyz`, and [`slo-rules.yml`](monitoring/slo-rules.yml) — 99.9% availability recording rules + fast/slow error-budget burn alerts.
- **AWS provider 6.x upgrade (Dec 2026)**: `hashicorp/aws` bumped `~> 5.0` → `~> 6.75`; modules refreshed to provider-6-compatible majors — EKS `~> 21.0` (renamed `name`/`kubernetes_version`/`endpoint_public_access` args), EC2 instance `~> 6.0` (`root_block_device` is now an object), ECR `~> 3.2`, ACM `~> 6.3`, Secrets Manager `~> 2.2`, RDS `~> 7.2` (`password` → write-only `password_wo`). Terraform `>= 1.11` required; Atlantis pinned to `v1.14.9`.
- **Remaining Terraform module majors (Dec 2026)**: all modules now on latest majors — VPC `~> 6.0`, S3 bucket `~> 5.0`, Route53 `~> 6.0` (zones+records merged into one module), ALB `~> 10.0`, SNS `~> 7.0`, SQS `~> 5.0`, DynamoDB `~> 5.0`, Lambda `~> 8.0`, EFS `~> 2.0`, IAM `~> 6.0` (`iam-assumable-role` → `iam-role` with `trust_policy_permissions`), SSM Parameter `~> 2.0`, CloudWatch `~> 6.0`. `terraform fmt` clean; `terraform validate` passes.
- **Docker Compose image refresh**: PostgreSQL `16-alpine` → `19-alpine`, Prometheus `v2.54.1` → `v3.17.0`, Alertmanager `v0.28.1` → `v0.35.1`, Loki `3.1.0` → `3.7.11`, Grafana `11.2.0` → `13.3.3`, Splunk `9.2.1` → `9.4.18`, Splunk UF `10.2.1` → `10.6.2.5`, OTel Collector `0.108.0` → `0.167.0` in [`docker/docker-compose.yml`](docker/docker-compose.yml).
- **Python dependency floors**: `pyyaml>=6.0.4`, `boto3`/`botocore>=1.44.23`, `ruamel.yaml>=0.19.1` in [`scripts/python/requirements.txt`](scripts/python/requirements.txt).
- **Container base image**: `alpine:3.20` → `alpine:3.25` in [`docker/app.Dockerfile`](docker/app.Dockerfile) (3.20 is EOL).
- **New script**: [`scripts/python/release_notes.py`](scripts/python/release_notes.py) generates a PDF release-notes report between git tags with categorized commits and matplotlib charts (deps: `matplotlib`, `reportlab` — added to `requirements.txt`).
- **New DevOps scripts (Dec 2026)**: bash — `preflight.sh` (toolchain/creds/cluster checks), `docker-cleanup.sh` (safe docker prune, dry-run default), `wait-for.sh` (rollout/pod/http waits), `argocd-sync.sh` (sync + health polling); python — `k8s_top.py` (pod usage), `aws_security_findings.py` (Security Hub), `s3_policy_audit.py` (public exposure), `tf_plan_summary.py` (plan JSON/text summary), `cert_expiry.py` (TLS expiry).

## Supported Stacks

| Stack | Detection Files & Purpose | Runner OS | Build & Test Commands |
| --- | --- | --- | --- |
| **Java (Maven)** | `pom.xml` (Maven Project Object Model) | `ubuntu-latest` | `./mvnw -B verify` or `mvn -B verify` (Maven cache enabled) |
| **Java / Kotlin (Gradle)** | `build.gradle` (Groovy DSL), `build.gradle.kts` (Kotlin DSL) | `ubuntu-latest` | `./gradlew build` or `gradle build` (Gradle cache enabled) |
| **Windows / .NET** | `*.sln` (Solution), `*.csproj` (C#), `*.fsproj` (F#), `*.vbproj` (VB.NET) | `windows-latest` | `dotnet restore`, `dotnet build`, `dotnet test` |
| **Windows C/C++ (MSBuild)** | `*.vcxproj` (Visual C++ MSBuild project) | `windows-latest` | `nuget restore` (for `.sln`), `msbuild /m /p:Configuration=Release` |
| **Node.js** (`npm`, `yarn`, `pnpm`) | `package.json` (manifest), `pnpm-lock.yaml`, `yarn.lock`, `package-lock.json` | `ubuntu-latest` | `npm ci`/`install`, `pnpm`/`yarn install`, then conditional `lint`/`build`/`test` scripts |
| **Python** | `pyproject.toml` (PEP 517/518), `requirements.txt` + `requirements-dev.txt` (pip), `setup.py` (setuptools), `Pipfile` (pipenv) | `ubuntu-latest` | Installs deps (`pip` cache), runs `pytest` with `unittest` fallback |
| **Go** | `go.mod` (Go module manifest) | `ubuntu-latest` | `go test -v ./...`, `go build ./...` |
| **Rust** | `Cargo.toml` (Cargo package manifest) | `ubuntu-latest` | `cargo test --verbose`, `cargo build --release` (with `rust-cache`) |
| **Docker (ECR, EKS & GHCR)** | `Dockerfile` / `docker/*.Dockerfile` (auto-detected path) | `ubuntu-latest` | Builds & pushes image to Amazon ECR and GHCR (`sha`, branch, `latest` tags), deploys to Amazon EKS |

## How It Works

1. **`detect`**: Scans the repository and emits:
   - `matrix`: JSON build matrix including `app_type` and `os` (plus `pm` for Node.js).
     - Sample (populated): `{"include":[{"app_type":"dotnet","os":"windows-latest"},{"app_type":"npm","pm":"npm","os":"ubuntu-latest"}]}`
     - Sample (empty): `{"include":[]}`
   - `has_projects`: `"true"` when at least one supported project is detected, otherwise `"false"`.
   - `has_docker`: `"true"` when a Dockerfile is present (root `Dockerfile`, `docker/Dockerfile`, or `docker/*.Dockerfile`), otherwise `"false"`.
   - `dockerfile`: Path of the detected Dockerfile (empty when none).
   - `app_type`: Detected primary application type (`unknown` if none).
2. **`build`**: Runs a matrix job across all detected stacks (`fail-fast: false`) on `ubuntu-latest` or `windows-latest`. Windows builds also upload `**/bin/Release/**` and `**/x64/Release/**` as workflow artifacts.
3. **`unsupported`**: Fails with a clear message if `app_type == 'unknown'`.
4. **`build-and-push-ecr`**: When `Dockerfile` is present and builds succeed (and the run is a `main` push or manual dispatch with `deploy=true`), authenticates to AWS via OIDC, logs in to Amazon ECR, and pushes images tagged with `${{ github.sha }}` and `latest`.
5. **`publish-github-packages`**: Builds and pushes the same image to GHCR (`ghcr.io/<owner>/<repo>`) with `sha`, branch, and `latest` tags using the built-in `GITHUB_TOKEN` (`packages: write`).
6. **`deploy-to-eks`**: Updates `kubeconfig` for the target EKS cluster, applies manifests from `k8s/` or `manifests/` if present, updates the deployment container image, and waits for `kubectl rollout status`.
7. **Additional Deploy Jobs**: `deploy-container-to-ecs` (ECS, supports `maven`/`gradle`/`docker`/`python`/`nodejs`/`rust` app types), `deploy-jar-to-ec2` (S3 + AWS SSM), `deploy-to-ec2` (standalone Node.js on EC2 via S3 + systemd, no containers), `deploy-rust-to-ec2` (standalone Rust binary on EC2 via S3 + systemd), and `deploy-flagger-canary` (Flagger canary analysis — applies `k8s/addons/flagger/` and triggers metric-based traffic shifting; requires `ENABLE_FLAGGER=true` on top of the standard AWS deploy gates) are also available in [`.github/workflows/CI-CD pipeline.yml`](.github/workflows/CI-CD%20pipeline.yml). All AWS deploy jobs require `ENABLE_AWS_DEPLOY=true` and only run on `main` pushes or manual dispatch with `deploy=true`.
8. **`ci-gate`**: Aggregates `detect`/`build`/`unsupported` results and fails if any job failed (skipped is allowed for stacks not present).
9. **`notify-failure`**: Runs whenever any build or deployment job fails (`always() && contains(needs.*.result, 'failure')`, gated by `ENABLE_EMAIL_ALERTS=true`) and sends an email alert via SMTP with the branch, commit, run link, and per-job status breakdown.

## DevOps Tools & Configurations

This repository includes an end-to-end DevOps toolchain covering CI/CD, containerization, local orchestration, Infrastructure as Code (IaC), Kubernetes packaging, monitoring, and security scanning:

| Tool | Files | Purpose & Configuration |
| --- | --- | --- |
| **GitHub Actions (CI/CD)** | [`.github/workflows/CI-CD pipeline.yml`](.github/workflows/CI-CD%20pipeline.yml) | Platform-independent polyglot CI/CD pipeline (`ubuntu-latest` & `windows-latest`), ECR + GHCR push, EKS/ECS/EC2 deploy, CI gate, and failure email alerts. Least-privilege `GITHUB_TOKEN`: `contents: read` workflow-wide, `id-token: write` only on AWS deploy jobs, `packages: write` only on the GHCR publish job |
| **Docker** | [`docker/app.Dockerfile`](docker/app.Dockerfile), [`docker/app.Dockerfile.dockerignore`](docker/app.Dockerfile.dockerignore) | Hardened non-root (`UID 10001`) container build on `alpine:3.25`, exposing port `8080` with `/healthz` `HEALTHCHECK` |
| **Docker Compose** | [`docker/docker-compose.yml`](docker/docker-compose.yml) | Local development stack running the app, PostgreSQL 19, Prometheus + Alertmanager, Grafana, Loki, Tempo (traces), Blackbox exporter (uptime probes), OpenTelemetry Collector, and Splunk indexer + Universal Forwarder. Internal service ports bind to `127.0.0.1`; credentials are env-overridable |
| **Kubernetes (`kubectl`)** | [`k8s/`](k8s/) | Production EKS manifests (RBAC/IRSA, ConfigMap/Secret, hardened Deployment, Service, ALB Ingress, HPA, PDB, NetworkPolicy) |
| **Argo CD (GitOps)** | [`gitops/argocd-application.yaml`](gitops/argocd-application.yaml) | Declarative GitOps `Application` syncing [`k8s/`](k8s/) to EKS with automated prune & self-heal |
| **Terraform (IaC)** | [`opentofu/terraform/main.tf`](opentofu/terraform/main.tf), [`addons.tf`](opentofu/terraform/addons.tf), [`variables.tf`](opentofu/terraform/variables.tf), [`outputs.tf`](opentofu/terraform/outputs.tf) | Provisions AWS VPC, Amazon ECR (`terraform-aws-modules/ecr ~> 3.2`), Amazon EKS (`terraform-aws-modules/eks ~> 21.0`), Amazon S3 (`terraform-aws-modules/s3-bucket ~> 5.0`), SSM-managed EC2 (`terraform-aws-modules/ec2-instance ~> 6.0`) on `hashicorp/aws ~> 6.75` (Terraform `>= 1.11`), plus opt-in ACM (`~> 6.3`)/Route53/Secrets Manager (`~> 2.2`)/ALB/CloudWatch/RDS (`~> 7.2`)/Backup/SNS/SQS/DynamoDB/ElastiCache/Lambda/EFS/IAM/SSM addons |
| **Helm** | [`helm/my-app/Chart.yaml`](helm/my-app/Chart.yaml), [`helm/my-app/values.yaml`](helm/my-app/values.yaml) | Parameterized Helm v2 chart metadata and values for multi-environment EKS deployments |
| **Kyverno (Policy)** | [`policies/kyverno-policies.yaml`](policies/kyverno-policies.yaml) | Admission `ClusterPolicy` enforcing non-root containers and CPU/memory requests & limits |
| **External Secrets Operator** | [`policies/external-secrets.yaml`](policies/external-secrets.yaml) | `SecretStore` & `ExternalSecret` syncing secrets from AWS Secrets Manager into Kubernetes |
| **Prometheus, Alertmanager, Grafana, Loki, Tempo, Blackbox, OTel & Splunk** | [`monitoring/prometheus.yml`](monitoring/prometheus.yml), [`monitoring/alert-rules.yml`](monitoring/alert-rules.yml), [`monitoring/slo-rules.yml`](monitoring/slo-rules.yml), [`monitoring/alertmanager.yml`](monitoring/alertmanager.yml), [`monitoring/loki-config.yaml`](monitoring/loki-config.yaml), [`monitoring/tempo-config.yaml`](monitoring/tempo-config.yaml), [`monitoring/blackbox.yml`](monitoring/blackbox.yml), [`monitoring/grafana/provisioning/datasources/datasource.yml`](monitoring/grafana/provisioning/datasources/datasource.yml), [`monitoring/otel-collector-config.yaml`](monitoring/otel-collector-config.yaml), [`monitoring/splunk/`](monitoring/splunk/) | Full observability stack: metrics scraping, blackbox uptime probes (`/healthz`, `/readyz`), SLO recording rules + error-budget burn alerts, alert rules routed through Alertmanager (severity-based receivers with commented PagerDuty/Slack/SMTP examples), Grafana datasources (Prometheus + Loki + Tempo), Loki log store with 30-day retention, OpenTelemetry OTLP collector shipping traces to Tempo, and Splunk log management (indexer + Universal Forwarder; Splunk Cloud HEC option documented) |
| **Security, SAST & IaC Lint** | [`.github/workflows/security-scan.yml`](.github/workflows/security-scan.yml), [`trivy/.trivyignore`](trivy/.trivyignore), [`sonar/sonar-project.properties`](sonar/sonar-project.properties) | Hadolint (Dockerfile), Trivy (vuln/misconfig/secret), Gitleaks (secret scanning), `dependency-review-action` (blocks PRs adding high/critical vulns), TFLint & Checkov (Terraform), plus SonarQube/SonarCloud config |
| **pre-commit** | [`.pre-commit-config.yaml`](.pre-commit-config.yaml) | Local pre-commit hooks for YAML lint, Gitleaks, Terraform fmt/TFLint, and Hadolint |
| **Renovate** | [`renovate.json`](renovate.json), [`.github/workflows/renovate.yml`](.github/workflows/renovate.yml) | Weekly scheduled dependency updates with per-ecosystem grouping (Actions, Docker, Terraform, Python) and SHA pinning for Actions; replaces Dependabot — set `RENOVATE_TOKEN` secret for full CI on Renovate PRs |
| **Backstage (IDP)** | [`backstage/app-config.yaml`](backstage/app-config.yaml), [`backstage/catalog-info.yaml`](backstage/catalog-info.yaml) | Developer portal config (auth/catalog/techdocs stubs) + Software Catalog entities describing this repo's Component and API |
| **k6 (Load Testing)** | [`tests/load/k6-smoke-test.js`](tests/load/k6-smoke-test.js) | Automated smoke & ramp-up load test validating `/healthz` latency (`p95 < 500ms`) and error rate (`< 1%`) |
| **Kubernetes Add-ons** | [`k8s/addons/`](k8s/addons/) | Example configs for cert-manager (Let's Encrypt issuer + cert), external-dns (Helm values), KEDA (ScaledObject + triggers), Flagger (canary + analysis templates, wired to `deploy-flagger-canary` CI job), Istio (Gateway/VirtualService/DestinationRule + AuthorizationPolicy zero-trust example; `scripts/bash/istio-mesh.sh` lifecycle helper and `scripts/python/istio_mesh_status.py` coverage report), Velero (backup Helm values), OpenCost (cost allocation Helm values) |
| **Local Dev Tooling** | [`Makefile`](Makefile), [`.editorconfig`](.editorconfig), [`config/.env.example`](config/.env.example), [`.envrc`](.envrc), [`k8s/skaffold.yaml`](k8s/skaffold.yaml), [`kind/cluster.yaml`](kind/cluster.yaml), [`scripts/`](scripts/) | `make up/down/test/k8s-apply/health/validate-yaml`, Skaffold dev loop, kind cluster lifecycle, direnv env loading |
| **Automation Scripts** | [`scripts/`](scripts/) | Bash: health checks, k8s dry-run validation, AWS OIDC bootstrap, manual EC2 SSM deploy, Postgres backup to S3. Python: YAML manifest linter, SMTP failure notifier, Splunk HEC log shipper — see the [Scripts](#automation-scripts) section |
| **IaC Extras** | [`opentofu/atlantis.yaml`](opentofu/atlantis.yaml), [`ansible/`](ansible/), [`packer/app.pkr.hcl`](packer/app.pkr.hcl) | Atlantis PR-driven Terraform automation, Ansible EC2 provisioning playbook, Packer AMI build (AL2023 + Docker + Node.js). `opentofu/terraform/` is also OpenTofu-compatible (`tofu init/plan/apply`) |
| **Repo Hygiene** | [`.gitignore`](.gitignore), [`.gitattributes`](.gitattributes), [`LICENSE`](LICENSE), [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md), [`CONTRIBUTING.md`](CONTRIBUTING.md), [`.editorconfig`](.editorconfig), [`.github/CODEOWNERS`](.github/CODEOWNERS), [`.github/pull_request_template.md`](.github/pull_request_template.md), [`.github/ISSUE_TEMPLATE/`](.github/ISSUE_TEMPLATE/), [`.github/labeler.yml`](.github/labeler.yml), [`.github/workflows/stale.yml`](.github/workflows/stale.yml), [`.github/workflows/label.yml`](.github/workflows/label.yml) | License, code of conduct, contribution guidelines (80-col style, security rules), ownership, PR/issue templates, path-based PR labeling, and stale-issue automation |

## Local Development

Quick start for working on this repo locally:

```bash
# Full local stack (app + postgres + prometheus/grafana/loki/tempo + otel + splunk)
make up            # or: docker compose -f docker/docker-compose.yml up -d
make logs          # tail logs
make test          # k6 smoke test (requires k6 installed)

# Kubernetes on a local kind cluster
make kind-create   # creates the 'devops' kind cluster
make k8s-apply     # kubectl apply -f k8s/
make skaffold-dev  # live-reload dev loop (requires skaffold)

# Infrastructure
make tf-plan       # terraform init + plan (OpenTofu works too)
make fmt           # terraform fmt
```

Optional tooling: `direnv allow` auto-loads `.env` (copy `config/.env.example` to `.env` first), `skaffold` enables `skaffold dev` live reload, and `kind` powers the local cluster used by `scripts/bash/kind-cluster.sh`.

> **Security note:** in `docker-compose.yml`, only the app port (`8080`) is published on all interfaces — Postgres, Grafana, Prometheus, Alertmanager, Loki, Tempo, Splunk, and OTel ports bind to `127.0.0.1`. Default credentials (`postgres`/`admin`/`changeme`) are dev-only and overridable via `.env` (`POSTGRES_PASSWORD`, `GRAFANA_ADMIN_PASSWORD`, `SPLUNK_PASSWORD`, `APP_DATABASE_URL`). Never expose this stack beyond localhost without changing them.

## Automation Scripts

Bash utilities live in [`scripts/bash/`](scripts/bash/), Python tools in
[`scripts/python/`](scripts/python/) (deps: `pip install -r
scripts/python/requirements.txt`).

### Bash (`scripts/bash/`)

| Script | Purpose |
|--------|---------|
| `health-check.sh` | Probe `/healthz` & `/readyz` with retries, colored output; `-h/-p/-s/-t/-r/-v/-k` flags or custom paths |
| `ssl-cert-check.sh` | TLS certificate expiry check for any host:port (`openssl s_client` + `-checkend`), warns inside `-w N` days |
| `disk-cleanup.sh` | Reclaim disk on EC2/CI runners: docker prune, journald vacuum, apt/yum caches, npm/pip caches; `--dry-run`/`--all` |
| `k8s-validate.sh` | Dry-run validate all `k8s/` manifests (`--server` needs a cluster, `--kubeconform` for static schema checks) |
| `pod-debug.sh` | Bundle `kubectl describe`/logs/events/cluster-info for a pod or deployment into a `.tar.gz` (`--previous` for crashed containers) |
| `deploy-rollback.sh` | `kubectl rollout` helper: `status`/`undo [--to-revision N]`/`restart`/`history` |
| `aws-oidc-setup.sh` | Bootstrap the GitHub→AWS OIDC provider + scoped IAM role (+ optional ECR repo); `--apply` to execute, dry-run by default |
| `ec2-deploy.sh` | Manual S3 upload + SSM remote deploy to EC2 (mirrors the CI flow); `--dry-run` supported |
| `aws-cost-report.sh` | Cost Explorer spend via AWS CLI (`--days`, `--granularity`, `--service`, `--format table`) |
| `aws-cost-optimization.sh` | Cost-waste findings via AWS CLI across EC2/EBS/EIP/snapshots/RDS/S3/CloudWatch Logs: unattached volumes, gp2→gp3 candidates, unassociated EIPs, old snapshots, stopped instances, incomplete multipart uploads, log groups without retention; `--json` output |
| `backup-postgres.sh` | `pg_dump -Fc` → S3 with configurable retention (`--keep N`) |
| `kind-cluster.sh` | Local `kind` cluster lifecycle helper (`create`/`delete`/`status`) using [`kind/cluster.yaml`](kind/cluster.yaml) |
| `preflight.sh` | Verify toolchain (git/docker/kubectl/aws/terraform/helm), AWS creds via `sts get-caller-identity`, and cluster reachability; `--tools-only`, `-n <ns>` |
| `docker-cleanup.sh` | Reclaim Docker disk: stopped containers, dangling images, build cache older than `--older-than` (default 168h); dry-run by default, `--apply`, `--all-images`, `--volumes` |
| `wait-for.sh` | Wait for `rollout`/`pod` condition/`http` endpoint with timeout + diagnostics on failure |
| `argocd-sync.sh` | `argocd app sync` + poll until `Synced`/`Healthy`; `--prune`, `--self-heal`, `--no-wait`, `-n <ns>` |
| `sign-image.sh` | Sign/verify container images with cosign — keyless (Sigstore Fulcio, default) or `--key`; `-i` identity regexp for verify |
| `istio-mesh.sh` | Istio lifecycle via istioctl/kubectl: `install` (profile/revision), `status`, `inject`/`uninject <ns>`, `analyze`, `verify <ns>` (proxy-status), `dashboard`, `uninstall` (confirmed) |

### Python (`scripts/python/`, requires `pip install -r scripts/python/requirements.txt`)

| Script | Purpose | Key modules |
|--------|---------|-------------|
| `validate_manifests.py` | Lint every YAML file; checks K8s manifests have `apiVersion`/`kind`/`metadata.name` | `pathlib`, `pyyaml`, `argparse`, `logging` |
| `notify_failure.py` | Send a CI/CD failure email via SMTP (local/cron use); reads `.env` for credentials | `smtplib`, `email.message`, `argparse`, `os` |
| `splunk_hec_shipper.py` | Ship NDJSON logs to Splunk HEC with batching + exponential backoff retries | `urllib.request`, `json`, `pathlib`, `argparse` |
| `splunk_index_cleanup.py` | Audit Splunk indexes (oversized, no retention, disabled, empty); `--older-than DAYS --apply` purges old events via `| delete` search, `--disable-pattern` disables indexes; dry-run default, `--fail-on-findings` for cron alerting | `urllib.request`, `ssl`, `json`, `base64`, `argparse` |
| `aws_inventory.py` | Inventory EC2/ECS/EKS/Lambda/RDS/S3 resources; table or JSON output | `boto3`, `botocore`, `argparse`, `json` |
| `cloudwatch_alarms.py` | List CW alarms by state; optionally publish firing alarms to SNS | `boto3` (paginators), `argparse`, `json` |
| `cw_logs_insights.py` | Run CloudWatch Logs Insights queries, poll to completion, render table/JSON | `boto3`, `time`, `argparse` |
| `ec2_ssm_run.py` | Execute shell commands/scripts on EC2 via SSM with polling (Python port of the deploy flow) | `boto3` SSM, `pathlib`, `argparse`, `time` |
| `aws_cost_optimizer.py` | Cost-waste findings across 12 AWS services: low-CPU/stopped EC2, low-CPU/oversized-node-group EKS clusters, gp2 volumes, unattached EBS, unassociated EIPs, old snapshots, stopped/low-CPU RDS, zero-invocation Lambda, S3 incomplete multipart uploads, CloudWatch log groups without retention, CE rightsizing recommendations | `boto3` (EC2/RDS/Lambda/S3/Logs/CW/CE), `datetime`, `argparse`, `json` |
| `yaml_edit.py` | Edit YAML files in place: `get`/`set`/`delete`/`keys`/`docs` via dot-paths (`spec.template.spec.containers.0.image`); preserves comments via ruamel.yaml round-trip; `-` for stdin/stdout | `ruamel.yaml`, `argparse`, `pathlib` |
| `k8s_edit.py` | Read & modify **live** K8s objects: `get`/`set`/`delete`/`yaml`/`apply`/`delete-resource` via `kubectl patch --type=json`; `--dry-run`, `-n`, `--context` | `subprocess` (kubectl), `json`, `argparse`, `shutil` |
| `k8s_manifest.py` | Scaffold K8s manifests in repo style (app.kubernetes.io labels, probes, securityContext): `deployment`/`service`/`configmap`/`secret`/`ingress`/`hpa`/`pdb`, or `bundle` for a full set | `yaml` (PyYAML), `argparse` |
| `release_notes.py` | Generate a PDF release-notes report between two git tags with categorized commits and charts (requires `matplotlib` & `reportlab`) | `matplotlib`, `reportlab`, `subprocess`, `argparse`, `dataclasses` |
| `k8s_top.py` | Pod CPU/memory usage from `kubectl top` sorted table; `--warn-mem PCT` flags pods near request limits | `subprocess` (kubectl), `json`, `argparse` |
| `aws_security_findings.py` | Security findings aggregated by severity/source/product/resource across Security Hub, GuardDuty, Inspector2, and Trusted Advisor; `--sources`, `--severity`, `--format json` | `boto3`, `argparse`, `collections` |
| `s3_policy_audit.py` | Audit buckets for public access block gaps, public bucket-policy statements, and public ACL grants | `boto3` S3, `argparse`, `json` |
| `tf_plan_summary.py` | Summarize `terraform plan -json` (or `--text`) output: action counts + changed resource addresses | `json`, `re`, `argparse`, `collections` |
| `cert_expiry.py` | TLS certificate days-to-expiry for host[:port] list; warns below `--warn-days`, `--format json` | `ssl`, `socket`, `argparse`, `json` |
| `istio_mesh_status.py` | Istio mesh coverage report: istiod health, per-namespace injection labels, pod sidecar coverage via kubectl; `--namespace`, `--context`, `--format json` | `subprocess` (kubectl), `json`, `argparse` |

```bash
make health ARGS="-h localhost -p 8080"   # health checks
make validate-yaml                        # lint all YAML
./scripts/python/splunk_hec_shipper.py --file app.log \
    --hec-url https://splunk:8088 --hec-token $TOKEN
python3 scripts/python/release_notes.py v1.2.0 --output release-notes.pdf
```

### Supply Chain Security

- **SBOM**: the `Security & Lint Scan` workflow generates an SPDX JSON
  SBOM of the repo via `anchore/sbom-action` (Syft) on every push/PR and
  uploads it as the `sbom-spdx-json` artifact (30-day retention).
- **Image signing**: [`sign-image.sh`](scripts/bash/sign-image.sh)
  signs/verifies images with cosign — keyless via Sigstore Fulcio by
  default, or `--key` for key-based signing:

  ```bash
  ./scripts/bash/sign-image.sh sign 123456789012.dkr.ecr.us-east-1.amazonaws.com/app:v1
  ./scripts/bash/sign-image.sh verify \
      -i 'https://github.com/anjan-tummalapalli/*' \
      123456789012.dkr.ecr.us-east-1.amazonaws.com/app:v1
  ```

- **Runtime verification** (optional): deploy
  [`sigstore/policy-controller`](https://github.com/sigstore/policy-controller)
  on EKS to enforce "only signed images run" via Kyverno-style policies.
- **Findings**: `aws_security_findings.py --sources securityhub guardduty
  inspector trusted-advisor` aggregates findings across all four AWS
  security services.

## Splunk Log Management (`monitoring/splunk/`)

The compose stack includes a local Splunk Enterprise indexer and a Universal Forwarder (UF) for log aggregation:

| Component | Image / Files | Details |
| --- | --- | --- |
| **Splunk indexer** | `splunk/splunk:9.2.1` (`splunk` service) | Web UI on `:8000` (admin / `SPLUNK_PASSWORD` env, default `changeme`), forwarder input on `:9997`, management on `:8089` |
| **Universal Forwarder** | `splunk/universalforwarder:10.2.1` (`splunk-uf` service) | Tails `/var/log/my-app` (shared `applogs` volume) and ships to the indexer via [`outputs.conf`](monitoring/splunk/outputs.conf) |
| **Index & parsing config** | [`indexes.conf`](monitoring/splunk/indexes.conf), [`props.conf`](monitoring/splunk/props.conf) | Creates `myapp`/`myapp_aws` indexes and JSON sourcetype parsing |
| **Forwarder config** | [`inputs.conf`](monitoring/splunk/inputs.conf), [`outputs.conf`](monitoring/splunk/outputs.conf) | `myapp:json` sourcetype → `myapp` index; includes a commented Splunk Cloud HEC example |

The `app` service mounts the `applogs` volume at `/var/log/my-app` — have the application write structured JSON logs there and they will appear in Splunk automatically. For Splunk Cloud, swap the UF `outputs.conf` `tcpout` group for the commented `[http]` HEC stanza.

## EC2 Rust Binary Deployment (`deploy-rust-to-ec2`)

For Rust projects (`Cargo.toml` detected), the `deploy-rust-to-ec2` job provides a container-free deployment path alongside the Node.js one:

1. **Build**: `cargo build --release` (with `rust-cache`), then resolves the binary name via `cargo metadata` (handles `[[bin]]` overrides).
2. **Upload**: Copies the binary to `s3://<S3_DEPLOY_BUCKET>/<commit-sha>/rust-app`.
3. **Deploy via SSM**: Downloads the binary to `EC2_APP_DIR` (`/opt/my-app`), installs it as an unprivileged `appuser` executable, and runs it under a systemd unit (`EC2_SERVICE_NAME`) with `RUST_LOG=info` and `Restart=always`.

No language runtime is required on the instance — the binary only needs a compatible libc (use a `x86_64-unknown-linux-musl` target for fully static builds). Same prerequisites as the Node.js deploy apply (SSM agent, instance profile with S3 read, `AWS_EC2_ROLE_ARN` with `ssm:SendCommand`/`s3:PutObject`, `ENABLE_AWS_DEPLOY=true`).

## Kubernetes Manifests (`k8s/`)

Production-grade Kubernetes manifests are located in [`k8s/`](k8s/) and are automatically applied by the `deploy-to-eks` job (`kubectl apply -n <EKS_NAMESPACE> -f k8s/`) followed by `kubectl set image` and `kubectl rollout status`. Each manifest file includes header comments documenting its tunable fields (e.g. HPA metric types, ALB ingress annotations, NetworkPolicy selectors, security contexts).

| File | Resources | Purpose & Key Features |
| --- | --- | --- |
| [`k8s/00-rbac.yaml`](k8s/00-rbac.yaml) | `ServiceAccount`, `Role`, `RoleBinding` | Dedicated service account with AWS EKS IRSA (`eks.amazonaws.com/role-arn`) annotation and least-privilege `ConfigMap` read access |
| [`k8s/01-config.yaml`](k8s/01-config.yaml) | `ConfigMap`, `Secret` | Non-sensitive runtime config (`APP_ENV`, `APP_PORT`, `LOG_LEVEL`, `OTEL_SERVICE_NAME`) and `Opaque` secret template |
| [`k8s/02-deployment.yaml`](k8s/02-deployment.yaml) | `Deployment` | Zero-downtime `RollingUpdate` (`maxUnavailable: 0`), non-root hardened `securityContext` (`readOnlyRootFilesystem: true`, dropped capabilities, `seccompProfile: RuntimeDefault`), `emptyDir` mounts, AZ `topologySpreadConstraints`, `podAntiAffinity`, `startupProbe`/`readinessProbe`/`livenessProbe`, resource requests/limits, and `preStop` graceful drain |
| [`k8s/03-service.yaml`](k8s/03-service.yaml) | `Service` | `ClusterIP` service routing port `80` → `8080` (`http`) with Prometheus scrape annotations |
| [`k8s/04-ingress.yaml`](k8s/04-ingress.yaml) | `Ingress` | AWS Load Balancer Controller (`alb`) ingress with HTTPS redirect, ACM TLS certificate annotation, and `/readyz` health checks |
| [`k8s/05-autoscaling-pdb.yaml`](k8s/05-autoscaling-pdb.yaml) | `HorizontalPodAutoscaler`, `PodDisruptionBudget` | Scales `2–10` replicas on CPU (`70%`) and memory (`80%`) with stabilization windows, plus `minAvailable: 1` PDB with `unhealthyPodEvictionPolicy: AlwaysAllow` for node drains/upgrades. Inline comments document all `autoscaling/v2` HPA metric types (Resource, Pods, Object, External, ContainerResource) with examples |
| [`k8s/06-network-policy.yaml`](k8s/06-network-policy.yaml) | `NetworkPolicy` | Restricts ingress to port `8080` and egress to CoreDNS (`kube-system:53`), HTTPS (`443`), and PostgreSQL (`5432`) |

### EKS Cluster Prerequisites / Dependencies

- **Cluster API Access**: The EKS endpoint is private-only (`cluster_endpoint_public_access = false` in Terraform). `kubectl`/CI deploys require VPN, a bastion, or re-enabling public access restricted via `cluster_endpoint_public_access_cidrs`.
- **AWS Load Balancer Controller**: Required for `ingressClassName: alb` in [`k8s/04-ingress.yaml`](k8s/04-ingress.yaml) (along with a valid ACM certificate ARN and `host`).
- **Kubernetes Metrics Server**: Required for `HorizontalPodAutoscaler` (`autoscaling/v2`) in [`k8s/05-autoscaling-pdb.yaml`](k8s/05-autoscaling-pdb.yaml).
- **NetworkPolicy Enforcement**: Requires Amazon VPC CNI Network Policy support (or Calico/Cilium) for [`k8s/06-network-policy.yaml`](k8s/06-network-policy.yaml).
- **EKS IRSA OIDC Provider**: Required if using `eks.amazonaws.com/role-arn` in [`k8s/00-rbac.yaml`](k8s/00-rbac.yaml).
- **Secrets Management (Recommended)**: Replace the placeholder values in [`k8s/01-config.yaml`](k8s/01-config.yaml) or manage them via AWS Secrets Manager CSI Driver / External Secrets Operator.

## Terraform / OpenTofu Infrastructure (`opentofu/terraform/`)

AWS infrastructure is provisioned using official Terraform AWS modules in [`opentofu/terraform/main.tf`](opentofu/terraform/main.tf), [`variables.tf`](opentofu/terraform/variables.tf), and [`outputs.tf`](opentofu/terraform/outputs.tf):

| Module | Source | Resources & Purpose |
| --- | --- | --- |
| `ecr` | `terraform-aws-modules/ecr/aws` (`~> 3.2`) | Amazon ECR repository with `IMMUTABLE` tags, `scan_on_push`, AES256 encryption, and 20-image lifecycle cleanup |
| `vpc` | `terraform-aws-modules/vpc/aws` (`~> 6.0`) | Multi-AZ VPC with public/private subnets and NAT gateway for EKS and EC2 |
| `eks` | `terraform-aws-modules/eks/aws` (`~> 21.0`) | Amazon EKS cluster (`v1.30`) with managed node group (`t3.medium`, 2–5 nodes); API endpoint is **private-only** (`endpoint_public_access = false`, the default) — reach it via VPN/bastion or re-enable public access with `endpoint_public_access_cidrs` |
| `s3_deploy_bucket` | `terraform-aws-modules/s3-bucket/aws` (`~> 5.0`) | Versioned, AES256-encrypted, private S3 bucket for JAR/artifact uploads (`S3_DEPLOY_BUCKET`) |
| `ec2_app` | `terraform-aws-modules/ec2-instance/aws` (`~> 6.0`) | Amazon Linux 2023 EC2 instance with encrypted `gp3` root volume, security group, and SSM + S3 IAM instance profile (`EC2_INSTANCE_ID`) |

Optional addons live in [`opentofu/terraform/addons.tf`](opentofu/terraform/addons.tf), each gated behind an `enable_*` variable (all default `false`):

| Module / Resource | Source | Purpose (enable flag) |
| --- | --- | --- |
| `acm_certificate` | `terraform-aws-modules/acm/aws` (`~> 6.3`) | ACM certificate + DNS validation (`enable_acm_certificate`, `domain_name`, `hosted_zone_name`) |
| `route53_zone` | `terraform-aws-modules/route53/aws` (`~> 6.0`) | Hosted zone + optional ALB alias A record in a single module (`enable_route53`, record gated on `enable_alb`) |
| `app_secret` | `terraform-aws-modules/secrets-manager/aws` (`~> 2.2`) | Secrets Manager secret for `DATABASE_URL`/`API_KEY` (`enable_secrets_manager`) |
| `alb` | `terraform-aws-modules/alb/aws` (`~> 10.0`) | Internet-facing ALB with HTTPS listener + target group → EC2 (`enable_alb`, `alb_ingress_cidr`); auto-wires the ACM cert when `enable_acm_certificate` is set |
| `cloudwatch_ec2_cpu_alarm` / `cloudwatch_alb_5xx_alarm` | `terraform-aws-modules/cloudwatch/aws//modules/metric-alarm` (`~> 6.0`) + native `aws_cloudwatch_dashboard` | CPU >80% and ALB 5XX alarms with optional SNS actions + dashboard (`enable_cloudwatch_alarms`, `alarm_sns_topic_arn`) |
| `rds` | `terraform-aws-modules/rds/aws` (`~> 7.2`) | PostgreSQL 16 instance in private subnets, encrypted storage (`enable_rds`, `db_instance_class`, `db_name`, `db_username`, `db_password`); master password is write-only (`password_wo`) with `manage_master_user_password = false` so `db_password` stays authoritative |
| AWS Backup | native `aws_backup_*` resources | Vault + daily plan (30-day retention) + IAM role for EC2/RDS (`enable_backup`, `backup_vault_name`) |
| `sns_topic` | `terraform-aws-modules/sns/aws` (`~> 7.0`) | SNS topic for application alerts (`enable_sns`) |
| `sqs_queue` | `terraform-aws-modules/sqs/aws` (`~> 5.0`) | SQS queue + DLQ (maxReceiveCount 5), long polling, SSE (`enable_sqs`, `sqs_queue_name`) |
| `dynamodb_table` | `terraform-aws-modules/dynamodb-table/aws` (`~> 5.0`) | DynamoDB table, on-demand billing, PITR + encryption (`enable_dynamodb`, `dynamodb_table_name`, `dynamodb_hash_key`) |
| `elasticache` | `terraform-aws-modules/elasticache/aws` (`~> 1.0`) | ElastiCache Redis replication group in private subnets, transit + at-rest encryption (`enable_elasticache`, `elasticache_node_type`, `elasticache_auth_token`) |
| `lambda_function` | `terraform-aws-modules/lambda/aws` (`~> 8.0`) | Lambda function; deployment package via `lambda_s3_package` `{bucket, key}` (`enable_lambda`, `lambda_runtime`, `lambda_handler`, `lambda_environment_variables`) |
| `efs` | `terraform-aws-modules/efs/aws` (`~> 2.0`) | Encrypted EFS file system with mount targets in each private subnet (`enable_efs`) |
| `app_iam_role` | `terraform-aws-modules/iam/aws//modules/iam-role` (`~> 6.0`) | IAM role assumable by EC2 (`trust_policy_permissions`) with attachable managed policies via `policies` map (`enable_app_iam_role`, `app_role_policy_arns`) |
| `ssm_parameter` | `terraform-aws-modules/ssm-parameter/aws` (`~> 2.0`) | SSM Parameter Store `/cluster/app/config` JSON entry (`enable_ssm_parameter`, `ssm_parameter_values`) |
| `app_log_group` | `terraform-aws-modules/cloudwatch/aws//modules/log-group` (`~> 6.0`) | CloudWatch log group `/cluster/app` with configurable retention (`enable_log_group`, `log_retention_days`) |

> **Note:** AWS provider `~> 6.75` is used throughout (`hashicorp/aws` in [`main.tf`](opentofu/terraform/main.tf)), so `terraform-aws-modules/wafv2` (which requires provider v6) is now compatible. For WAF, use `terraform-aws-modules/wafv2/aws` or native `aws_wafv2_*` resources. Terraform `>= 1.11.0` is required (write-only arguments); Atlantis runs `v1.14.9` per [`atlantis.yaml`](opentofu/atlantis.yaml).

### Usage & Outputs

```bash
cd opentofu/terraform
terraform init     # or: tofu init (OpenTofu-compatible)
terraform plan     # or: tofu plan
terraform apply    # or: tofu apply
```

Key outputs (`terraform output`): `ecr_repository_url`, `eks_cluster_name`, `eks_cluster_endpoint`, `s3_deploy_bucket_name`, `ec2_instance_id`, plus addon outputs (`acm_certificate_arn`, `alb_dns_name`, `route53_nameservers`, `app_secret_arn`, `rds_endpoint`, `backup_vault_name`, `cloudwatch_dashboard_name`, `sns_topic_arn`, `sqs_queue_url`, `sqs_dlq_arn`, `dynamodb_table_arn`, `elasticache_primary_endpoint`, `lambda_function_arn`, `efs_dns_name`, `app_iam_role_arn`, `ssm_parameter_arn`, `cloudwatch_log_group_name`).

## SonarCloud / SonarQube Configuration (`sonar/sonar-project.properties`)

Static code analysis and quality gate settings are configured in [`sonar/sonar-project.properties`](sonar/sonar-project.properties):

| Property | Value / Source | Purpose |
| --- | --- | --- |
| `sonar.projectKey` | `anjanbeast108-my-app` | Unique project identifier in SonarCloud |
| `sonar.organization` | `anjanbeast108` | SonarCloud organization key |
| `sonar.host.url` | `https://sonarcloud.io` | SonarCloud server endpoint (change to your self-hosted URL for SonarQube) |
| `sonar.token` | `${SONARCLOUD_TOKEN}` | Authentication token supplied via GitHub Actions secret `SONARCLOUD_TOKEN` |
| `sonar.sources` | `.` | Root source directory to analyze |
| `sonar.exclusions` | `**/node_modules/**,**/.terraform/**,**/terraform.tfstate,**/terraform.tfstate.backup` | Excludes dependencies and Terraform state files from analysis |
| `sonar.sourceEncoding` | `UTF-8` | Source file character encoding |
| `sonar.language` | `java` | Primary language setting (remove or adjust for multi-language auto-detection) |
| `sonar.junit.reportPaths` | `target/surefire-reports,target/test-results` | Paths to JUnit XML test reports |
| `sonar.projectName` / `sonar.projectVersion` | `${GITHUB_REF_NAME}` / `${GITHUB_SHA}` | Dynamic branch name and commit SHA metadata for each scan |

> **Note**: [`sonar/sonar-project.properties`](sonar/sonar-project.properties) currently has initial placeholder keys at lines 1–5 followed by the SonarCloud overrides on lines 8–29 (the later values take precedence). Most Sonar scanners expect this file at the repo root — pass the path explicitly (e.g. `sonar.projectBaseDir`/scanner args) if a scanner doesn't pick it up from `sonar/`.

## EC2 Standalone Deployment (`deploy-to-ec2`)

The `deploy-to-ec2` job deploys Node.js applications to a single EC2 instance **without containers** — the app runs directly on the host under a systemd service. It triggers when `app_type == 'nodejs'` and runs in parallel with the container-based EKS/ECS deploy jobs. Deployment uses AWS SSM (`AWS-RunShellScript`) — no SSH keys or open management ports are required.

### Flow

1. **Build**: Checks out the repo, installs dependencies (`npm`/`yarn`/`pnpm` based on the lockfile), and runs `npm run build`.
2. **Package**: Reinstalls production-only dependencies (`--omit=dev` / `--production` / `--prod`) so dev tooling is not shipped, then creates `app.tar.gz`.
3. **Upload**: Copies the tarball to `s3://<S3_DEPLOY_BUCKET>/<commit-sha>/app.tar.gz`.
4. **Deploy via SSM**: Sends a script to `EC2_INSTANCE_ID` that:
   - Downloads and extracts the artifact to `EC2_APP_DIR` (`/opt/my-app`)
   - Installs the Node.js runtime via `dnf`/`yum`/`apt-get` if missing
   - Creates an unprivileged `appuser` and a systemd unit (`EC2_SERVICE_NAME`) running `npm start` with `NODE_ENV=production` and `PORT=EC2_APP_PORT`
   - Enables and restarts the service, then reports status
5. **Verify**: Polls the SSM command for up to 10 minutes and fails the workflow if the remote script fails.

### EC2 Instance Prerequisites

- **SSM agent** running (included in Amazon Linux 2023 / Ubuntu AMIs)
- **Instance profile IAM role** with `AmazonSSMManagedInstanceCore` plus `s3:GetObject` on `S3_DEPLOY_BUCKET`
- **GitHub Actions IAM role** (`AWS_EC2_ROLE_ARN`) with `ssm:SendCommand`, `ssm:GetCommandInvocation`, and `s3:PutObject` on the deploy bucket
- **Security group** inbound rule for `EC2_APP_PORT` (`8080`)
- Node.js is installed automatically by the deploy script if absent; the app must expose a `start` script in `package.json`

### EC2 Environment Variables

| Variable | Default / Example | Purpose |
| --- | --- | --- |
| `EC2_INSTANCE_ID` | `i-0123456789abcdef0` | Target EC2 instance ID |
| `EC2_APP_DIR` | `/opt/my-app` | Directory the artifact is extracted to |
| `EC2_SERVICE_NAME` | `my-app` | systemd service name |
| `EC2_APP_PORT` | `8080` | Port passed to the app via `PORT` env var |

## Configuration

Update the top-level `env:` block in [`.github/workflows/CI-CD pipeline.yml`](.github/workflows/CI-CD%20pipeline.yml) and configure repository secrets:

- **`env` variables**: `AWS_REGION`, `ECR_REPOSITORY`, `EKS_CLUSTER_NAME`, `EKS_NAMESPACE`, `EKS_DEPLOYMENT`, `CONTAINER_NAME`, `ECS_TASK_DEFINITION`, `ECS_SERVICE`, `ECS_CLUSTER`, `S3_DEPLOY_BUCKET`, `EC2_INSTANCE_ID`, `EC2_APP_DIR`, `EC2_SERVICE_NAME`, `EC2_APP_PORT`
- **Repository secrets (AWS OIDC)**: `AWS_ECR_ROLE_ARN`, `AWS_EKS_ROLE_ARN`, `AWS_EC2_ROLE_ARN`
- **GitHub Environments**: All deploy jobs (`deploy-to-eks`, `deploy-flagger-canary`, `deploy-container-to-ecs`, `deploy-jar-to-ec2`, `deploy-to-ec2`, `deploy-rust-to-ec2`) run under the `development` environment — update the `environment:` key in the workflow or create matching GitHub environments with environment-scoped secrets/approval rules as needed
- **Repository variables (feature flags)**: AWS deploy jobs and email alerts are gated behind variables so CI passes before AWS/SMTP is provisioned:
  - `ENABLE_AWS_DEPLOY`: set to `true` to enable `build-and-push-ecr`, `deploy-to-eks`, `deploy-container-to-ecs`, `deploy-jar-to-ec2`, `deploy-to-ec2`, `deploy-rust-to-ec2`, and `deploy-flagger-canary`
  - `ENABLE_FLAGGER`: set to `true` (with `ENABLE_AWS_DEPLOY`) to enable the Flagger canary deploy job — requires Flagger + a service mesh installed on EKS
  - `ENABLE_EMAIL_ALERTS`: set to `true` to enable the `notify-failure` SMTP email job (requires the SMTP secrets below)
- **Repository secrets (Email alerts)**: `SMTP_SERVER`, `SMTP_PORT` (defaults to `587`), `SMTP_USERNAME`, `SMTP_PASSWORD`, `ALERT_EMAIL_TO`
- **Repository secrets (SonarCloud)**: `SONARCLOUD_TOKEN`
- **Token permissions**: `GITHUB_TOKEN` is scoped per job — `contents: read` everywhere, `id-token: write` only where AWS OIDC is used, `packages: write` only for GHCR publish. `security-scan.yml` runs with `contents: read` only
