# Universal GitHub CI/CD Pipeline

A **platform-independent** GitHub Actions CI/CD workflow ([`.github/workflows/CI-CD pipeline.yml`](.github/workflows/CI-CD%20pipeline.yml)) that **supports all active build types** across Linux and Windows runners. It automatically detects the language/framework in any repository, runs builds and tests on the appropriate runner (`ubuntu-latest` or `windows-latest`), builds and pushes Docker images to Amazon ECR, and deploys to Amazon EKS (with ECS and EC2 deployment jobs also included).

## Repository Structure

```text
.
├── .github/
│   ├── dependabot.yml
│   └── workflows/
│       ├── CI-CD pipeline.yml       # Main polyglot CI/CD + ECR/EKS/ECS/EC2 + email alerts
│       ├── ci-cd.yml                # Lightweight polyglot CI + GHCR workflow
│       └── security-scan.yml        # Hadolint, Trivy, Gitleaks, TFLint, Checkov
├── .pre-commit-config.yaml
├── Dockerfile
├── .dockerignore
├── docker-compose.yml               # App, PostgreSQL 16, Prometheus, Loki, Grafana, OTel
├── sonar-project.properties         # SonarCloud / SonarQube configuration
├── k8s/                             # Production EKS manifests (RBAC, Config, Deploy, Service, Ingress, HPA/PDB, NetPol)
├── helm/my-app/                     # Helm chart (Chart.yaml, values.yaml)
├── gitops/argocd-application.yaml   # Argo CD GitOps Application
├── policies/                        # Kyverno ClusterPolicy & External Secrets Operator
├── terraform/                       # AWS VPC, ECR, EKS, EC2, and S3 modules (main.tf, variables.tf, outputs.tf)
├── monitoring/                      # Prometheus, alert rules, Grafana datasources, OTel collector
└── tests/load/k6-smoke-test.js      # k6 smoke & load test
```

## Key Highlights

- **Platform-Independent Builds**: Dynamically selects `ubuntu-latest` or `windows-latest` per detected project via the matrix `os` field, supporting single-stack and multi-stack repositories seamlessly.
- **Supports All Active Build Types**: Automatically detects and builds Java (Maven & Gradle), .NET / Windows (`*.sln`, `*.csproj`, `*.fsproj`, `*.vbproj`), Windows native C/C++ (MSBuild `*.vcxproj`), Node.js (`npm`, `yarn`, `pnpm`), Python, Go, and Docker.
- **Container & Kubernetes Delivery**: Builds Docker images, pushes to Amazon ECR, and rolls out updates to Amazon EKS (with ECS and EC2 deployment jobs also included).
- **Failure Email Alerts**: Automatically sends an SMTP email notification (`notify-failure`) with run details and per-job statuses if any build or deployment job fails.

## Supported Stacks

| Stack | Detection Files & Purpose | Runner OS | Build & Test Commands |
| --- | --- | --- | --- |
| **Java (Maven)** | `pom.xml` (Maven Project Object Model) | `ubuntu-latest` | `mvn -B verify` |
| **Java / Kotlin (Gradle)** | `build.gradle` (Groovy DSL), `build.gradle.kts` (Kotlin DSL) | `ubuntu-latest` | `gradle build` |
| **Windows / .NET** | `*.sln` (Solution), `*.csproj` (C#), `*.fsproj` (F#), `*.vbproj` (VB.NET) | `windows-latest` | `dotnet restore`, `dotnet build`, `dotnet test` |
| **Windows C/C++ (MSBuild)** | `*.vcxproj` (Visual C++ MSBuild project) | `windows-latest` | `nuget restore` (for `.sln`), `msbuild /m /p:Configuration=Release` |
| **Node.js** (`npm`, `yarn`, `pnpm`) | `package.json` (manifest), `pnpm-lock.yaml`, `yarn.lock`, `package-lock.json` | `ubuntu-latest` | Installs deps, runs `npm run build` and `npm test --if-present` |
| **Python** | `pyproject.toml` (PEP 517/518), `requirements.txt` (pip), `setup.py` (setuptools) | `ubuntu-latest` | Installs deps, runs `pytest` |
| **Go** | `go.mod` (Go module manifest) | `ubuntu-latest` | `go test -v ./...`, `go build ./...` |
| **Docker (ECR & EKS)** | `Dockerfile` (container build instructions) | `ubuntu-latest` | Builds & pushes image to Amazon ECR, deploys to Amazon EKS |

## How It Works

1. **`detect`**: Scans the repository and emits:
   - `matrix`: JSON build matrix including `app_type` and `os` (plus `pm` for Node.js).
     - Sample (populated): `{"include":[{"app_type":"dotnet","os":"windows-latest"},{"app_type":"npm","pm":"npm","os":"ubuntu-latest"}]}`
     - Sample (empty): `{"include":[]}`
   - `has_projects`: `"true"` when at least one supported project is detected, otherwise `"false"`.
   - `has_docker`: `"true"` when a `Dockerfile` is present, otherwise `"false"`.
   - `app_type`: Detected primary application type (`unknown` if none).
2. **`build`**: Runs a matrix job across all detected stacks (`fail-fast: false`) on `ubuntu-latest` or `windows-latest`. Windows builds also upload `**/bin/Release/**` and `**/x64/Release/**` as workflow artifacts.
3. **`unsupported`**: Fails with a clear message if `app_type == 'unknown'`.
4. **`build-and-push-ecr`**: When `Dockerfile` is present and builds succeed, authenticates to AWS via OIDC, logs in to Amazon ECR, and pushes images tagged with `${{ github.sha }}` and `latest`.
5. **`deploy-to-eks`**: Updates `kubeconfig` for the target EKS cluster, applies manifests from `k8s/` or `manifests/` if present, updates the deployment container image, and waits for `kubectl rollout status`.
6. **Additional Deploy Jobs**: `deploy-container-to-ecs` (ECS) and `deploy-jar-to-ec2` (S3 + AWS SSM) are also available in [`.github/workflows/CI-CD pipeline.yml`](.github/workflows/CI-CD%20pipeline.yml).
7. **`notify-failure`**: Runs whenever any build or deployment job fails (`always() && contains(needs.*.result, 'failure')`) and sends an email alert via SMTP with the branch, commit, run link, and per-job status breakdown.

## DevOps Tools & Configurations

This repository includes an end-to-end DevOps toolchain covering CI/CD, containerization, local orchestration, Infrastructure as Code (IaC), Kubernetes packaging, monitoring, and security scanning:

| Tool | Files | Purpose & Configuration |
| --- | --- | --- |
| **GitHub Actions (CI/CD)** | [`.github/workflows/CI-CD pipeline.yml`](.github/workflows/CI-CD%20pipeline.yml), [`.github/workflows/ci-cd.yml`](.github/workflows/ci-cd.yml) | Platform-independent polyglot CI/CD pipelines (`ubuntu-latest` & `windows-latest`), ECR/GHCR push, EKS/ECS/EC2 deploy, and failure email alerts |
| **Docker** | [`Dockerfile`](Dockerfile), [`.dockerignore`](.dockerignore) | Hardened non-root (`UID 10001`) container build exposing port `8080` with `/healthz` `HEALTHCHECK` |
| **Docker Compose** | [`docker-compose.yml`](docker-compose.yml) | Local development stack running the app, PostgreSQL 16, Prometheus, Grafana, Loki, and OpenTelemetry Collector |
| **Kubernetes (`kubectl`)** | [`k8s/`](k8s/) | Production EKS manifests (RBAC/IRSA, ConfigMap/Secret, hardened Deployment, Service, ALB Ingress, HPA, PDB, NetworkPolicy) |
| **Argo CD (GitOps)** | [`gitops/argocd-application.yaml`](gitops/argocd-application.yaml) | Declarative GitOps `Application` syncing [`k8s/`](k8s/) to EKS with automated prune & self-heal |
| **Terraform (IaC)** | [`terraform/main.tf`](terraform/main.tf), [`terraform/variables.tf`](terraform/variables.tf), [`terraform/outputs.tf`](terraform/outputs.tf) | Provisions AWS VPC, Amazon ECR (`terraform-aws-modules/ecr`), Amazon EKS (`terraform-aws-modules/eks`), Amazon S3 (`terraform-aws-modules/s3-bucket`), and SSM-managed EC2 (`terraform-aws-modules/ec2-instance`) |
| **Helm** | [`helm/my-app/Chart.yaml`](helm/my-app/Chart.yaml), [`helm/my-app/values.yaml`](helm/my-app/values.yaml) | Parameterized Helm v2 chart metadata and values for multi-environment EKS deployments |
| **Kyverno (Policy)** | [`policies/kyverno-policies.yaml`](policies/kyverno-policies.yaml) | Admission `ClusterPolicy` enforcing non-root containers and CPU/memory requests & limits |
| **External Secrets Operator** | [`policies/external-secrets.yaml`](policies/external-secrets.yaml) | `SecretStore` & `ExternalSecret` syncing secrets from AWS Secrets Manager into Kubernetes |
| **Prometheus, Grafana, Loki & OTel** | [`monitoring/prometheus.yml`](monitoring/prometheus.yml), [`monitoring/alert-rules.yml`](monitoring/alert-rules.yml), [`monitoring/grafana/provisioning/datasources/datasource.yml`](monitoring/grafana/provisioning/datasources/datasource.yml), [`monitoring/otel-collector-config.yaml`](monitoring/otel-collector-config.yaml) | Full observability stack: metrics scraping & alerts, Grafana dashboards (Prometheus + Loki datasources), and OpenTelemetry OTLP collector |
| **Security, SAST & IaC Lint** | [`.github/workflows/security-scan.yml`](.github/workflows/security-scan.yml), [`sonar-project.properties`](sonar-project.properties) | Hadolint (Dockerfile), Trivy (vulns/misconfig/secrets), Gitleaks (secret scanning), TFLint & Checkov (Terraform), plus SonarQube/SonarCloud config |
| **pre-commit** | [`.pre-commit-config.yaml`](.pre-commit-config.yaml) | Local pre-commit hooks for YAML lint, Gitleaks, Terraform fmt/TFLint, and Hadolint |
| **Dependabot** | [`.github/dependabot.yml`](.github/dependabot.yml) | Weekly automated dependency update PRs for GitHub Actions, Docker, and Terraform |
| **k6 (Load Testing)** | [`tests/load/k6-smoke-test.js`](tests/load/k6-smoke-test.js) | Automated smoke & ramp-up load test validating `/healthz` latency (`p95 < 500ms`) and error rate (`< 1%`) |

## Kubernetes Manifests (`k8s/`)

Production-grade Kubernetes manifests are located in [`k8s/`](k8s/) and are automatically applied by the `deploy-to-eks` job (`kubectl apply -n <EKS_NAMESPACE> -f k8s/`) followed by `kubectl set image` and `kubectl rollout status`.

| File | Resources | Purpose & Key Features |
| --- | --- | --- |
| [`k8s/00-rbac.yaml`](k8s/00-rbac.yaml) | `ServiceAccount`, `Role`, `RoleBinding` | Dedicated service account with AWS EKS IRSA (`eks.amazonaws.com/role-arn`) annotation and least-privilege `ConfigMap` read access |
| [`k8s/01-config.yaml`](k8s/01-config.yaml) | `ConfigMap`, `Secret` | Non-sensitive runtime config (`APP_ENV`, `APP_PORT`, `LOG_LEVEL`, `OTEL_SERVICE_NAME`) and `Opaque` secret template |
| [`k8s/02-deployment.yaml`](k8s/02-deployment.yaml) | `Deployment` | Zero-downtime `RollingUpdate` (`maxUnavailable: 0`), non-root hardened `securityContext` (`readOnlyRootFilesystem: true`, dropped capabilities, `seccompProfile: RuntimeDefault`), `emptyDir` mounts, AZ `topologySpreadConstraints`, `podAntiAffinity`, `startupProbe`/`readinessProbe`/`livenessProbe`, resource requests/limits, and `preStop` graceful drain |
| [`k8s/03-service.yaml`](k8s/03-service.yaml) | `Service` | `ClusterIP` service routing port `80` → `8080` (`http`) with Prometheus scrape annotations |
| [`k8s/04-ingress.yaml`](k8s/04-ingress.yaml) | `Ingress` | AWS Load Balancer Controller (`alb`) ingress with HTTPS redirect, ACM TLS certificate annotation, and `/readyz` health checks |
| [`k8s/05-autoscaling-pdb.yaml`](k8s/05-autoscaling-pdb.yaml) | `HorizontalPodAutoscaler`, `PodDisruptionBudget` | Scales `2–10` replicas on CPU (`70%`) and memory (`80%`) with stabilization windows, plus `minAvailable: 1` PDB for node drains/upgrades |
| [`k8s/06-network-policy.yaml`](k8s/06-network-policy.yaml) | `NetworkPolicy` | Restricts ingress to port `8080` and egress to CoreDNS (`kube-system:53`), HTTPS (`443`), and PostgreSQL (`5432`) |

### EKS Cluster Prerequisites / Dependencies

- **AWS Load Balancer Controller**: Required for `ingressClassName: alb` in [`k8s/04-ingress.yaml`](k8s/04-ingress.yaml) (along with a valid ACM certificate ARN and `host`).
- **Kubernetes Metrics Server**: Required for `HorizontalPodAutoscaler` (`autoscaling/v2`) in [`k8s/05-autoscaling-pdb.yaml`](k8s/05-autoscaling-pdb.yaml).
- **NetworkPolicy Enforcement**: Requires Amazon VPC CNI Network Policy support (or Calico/Cilium) for [`k8s/06-network-policy.yaml`](k8s/06-network-policy.yaml).
- **EKS IRSA OIDC Provider**: Required if using `eks.amazonaws.com/role-arn` in [`k8s/00-rbac.yaml`](k8s/00-rbac.yaml).
- **Secrets Management (Recommended)**: Replace the placeholder values in [`k8s/01-config.yaml`](k8s/01-config.yaml) or manage them via AWS Secrets Manager CSI Driver / External Secrets Operator.

## Terraform Infrastructure (`terraform/`)

AWS infrastructure is provisioned using official Terraform AWS modules in [`terraform/main.tf`](terraform/main.tf), [`terraform/variables.tf`](terraform/variables.tf), and [`terraform/outputs.tf`](terraform/outputs.tf):

| Module | Source | Resources & Purpose |
| --- | --- | --- |
| `ecr` | `terraform-aws-modules/ecr/aws` (`~> 2.0`) | Amazon ECR repository with `IMMUTABLE` tags, `scan_on_push`, AES256 encryption, and 20-image lifecycle cleanup |
| `vpc` | `terraform-aws-modules/vpc/aws` (`~> 5.0`) | Multi-AZ VPC with public/private subnets and NAT gateway for EKS and EC2 |
| `eks` | `terraform-aws-modules/eks/aws` (`~> 20.0`) | Amazon EKS cluster (`v1.30`) with managed node group (`t3.medium`, 2–5 nodes) |
| `s3_deploy_bucket` | `terraform-aws-modules/s3-bucket/aws` (`~> 4.0`) | Versioned, AES256-encrypted, private S3 bucket for JAR/artifact uploads (`S3_DEPLOY_BUCKET`) |
| `ec2_app` | `terraform-aws-modules/ec2-instance/aws` (`~> 5.0`) | Amazon Linux 2023 EC2 instance with encrypted `gp3` root volume, security group, and SSM + S3 IAM instance profile (`EC2_INSTANCE_ID`) |

### Usage & Outputs

```bash
cd terraform
terraform init
terraform plan
terraform apply
```

Key outputs (`terraform output`): `ecr_repository_url`, `eks_cluster_name`, `eks_cluster_endpoint`, `s3_deploy_bucket_name`, and `ec2_instance_id`.

## SonarCloud / SonarQube Configuration (`sonar-project.properties`)

Static code analysis and quality gate settings are configured in [`sonar-project.properties`](sonar-project.properties):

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

> **Note**: [`sonar-project.properties`](sonar-project.properties) currently has initial placeholder keys at lines 1–5 followed by the SonarCloud overrides on lines 8–29 (the later values take precedence).

## Configuration

Update the top-level `env:` block in [`.github/workflows/CI-CD pipeline.yml`](.github/workflows/CI-CD%20pipeline.yml) and configure repository secrets:

- **`env` variables**: `AWS_REGION`, `ECR_REPOSITORY`, `EKS_CLUSTER_NAME`, `EKS_NAMESPACE`, `EKS_DEPLOYMENT`, `CONTAINER_NAME`, `ECS_TASK_DEFINITION`, `ECS_SERVICE`, `ECS_CLUSTER`, `S3_DEPLOY_BUCKET`, `EC2_INSTANCE_ID`
- **Repository secrets (AWS OIDC)**: `AWS_ECR_ROLE_ARN`, `AWS_EKS_ROLE_ARN`
- **Repository secrets (Email alerts)**: `SMTP_SERVER`, `SMTP_PORT` (defaults to `587`), `SMTP_USERNAME`, `SMTP_PASSWORD`, `ALERT_EMAIL_TO`
- **Repository secrets (SonarCloud)**: `SONARCLOUD_TOKEN`
