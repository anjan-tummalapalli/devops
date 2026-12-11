# ---------------------------------------------------------------------------
# Local development tasks — run `make help` for the full list
# ---------------------------------------------------------------------------
SHELL := /bin/bash
COMPOSE := docker compose -f docker/docker-compose.yml
K8S_DIR := k8s
TF_DIR := opentofu/terraform

.PHONY: help up down logs ps build test clean fmt lint k8s-apply \
        k8s-delete kind-create kind-delete tf-init tf-plan tf-apply \
        skaffold-dev skaffold-run health k8s-validate validate-yaml \
        py-deps cert-check cleanup pod-debug rollback aws-inventory alarms \
        cost-opt cost-report k8s-edit

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk -F':.*?## ' '{printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

## ---------- Local stack (docker compose) ----------

up: ## Start the full local stack (app + db + monitoring + splunk)
	$(COMPOSE) up -d

down: ## Stop the local stack
	$(COMPOSE) down

logs: ## Tail logs for all services
	$(COMPOSE) logs -f

ps: ## Show service status
	$(COMPOSE) ps

build: ## Rebuild the app image
	$(COMPOSE) build

test: ## Run the k6 smoke test against localhost:8080
	@if command -v k6 >/dev/null; then k6 run tests/load/k6-smoke-test.js; \
	else echo "k6 not installed: grafana.com/docs/k6"; fi

clean: ## Remove containers, volumes, and images
	$(COMPOSE) down -v --rmi local

## ---------- Kubernetes ----------

k8s-apply: ## Apply all k8s/ manifests to the current context
	kubectl apply -f $(K8S_DIR)/

k8s-delete: ## Delete all k8s/ manifests from the current context
	kubectl delete -f $(K8S_DIR)/ --ignore-not-found

kind-create: ## Create a kind cluster named devops and load images
	scripts/bash/kind-cluster.sh create

kind-delete: ## Delete the kind cluster
	scripts/bash/kind-cluster.sh delete

skaffold-dev: ## Live-reload dev loop against the kind cluster
	skaffold dev -f k8s/skaffold.yaml

skaffold-run: ## One-shot build + deploy via skaffold
	skaffold run -f k8s/skaffold.yaml

## ---------- Terraform / OpenTofu ----------

tf-init: ## terraform init (works with OpenTofu too: tofu init)
	cd $(TF_DIR) && terraform init

tf-plan: tf-init ## terraform plan
	cd $(TF_DIR) && terraform plan

tf-apply: tf-init ## terraform apply
	cd $(TF_DIR) && terraform apply

## ---------- Quality ----------

fmt: ## Format files (terraform fmt + prettier-style yaml check)
	cd $(TF_DIR) && terraform fmt -recursive
	@echo "Run 'terraform validate' inside $(TF_DIR) afterwards"

lint: ## Run available linters
	@if command -v tflint >/dev/null; then \
		cd $(TF_DIR) && tflint --init && tflint; fi
	@if command -v hadolint >/dev/null; then hadolint docker/app.Dockerfile; fi

## ---------- Scripts ----------

health: ## Probe /healthz & /readyz (ARGS="-h host -p 8080")
	scripts/bash/health-check.sh $(ARGS)

k8s-validate: ## Dry-run validate k8s/ manifests (ARGS="--server")
	scripts/bash/k8s-validate.sh $(ARGS)

validate-yaml: py-deps ## Lint all YAML via validate_manifests.py
	python3 scripts/python/validate_manifests.py $(ARGS)

py-deps: ## Install Python deps for scripts/python/
	python3 -m pip install -r scripts/python/requirements.txt

cert-check: ## TLS cert expiry (HOSTS="example.com www.example.com")
	scripts/bash/ssl-cert-check.sh $(HOSTS)

cleanup: ## Reclaim disk (docker, journals, package caches)
	scripts/bash/disk-cleanup.sh $(ARGS)

pod-debug: ## Pod diagnostics (TARGET=my-app NS=default)
	scripts/bash/pod-debug.sh $(TARGET) -n $(NS)

rollback: ## kubectl rollout helper (ACTION=undo TARGET=my-app)
	scripts/bash/deploy-rollback.sh $(ACTION) $(TARGET) -n $(NS)

aws-inventory: py-deps ## AWS inventory: EC2/ECS/EKS/Lambda/RDS/S3
	python3 scripts/python/aws_inventory.py $(ARGS)

alarms: py-deps ## CW alarm triage (ARGS="--state ALARM")
	python3 scripts/python/cloudwatch_alarms.py $(ARGS)

cost-opt: ## AWS cost-waste findings (ARGS="--checks ebs eip --format json")
	python3 scripts/python/aws_cost_optimizer.py $(ARGS)

cost-report: ## AWS spend report (ARGS="--days 30 --format table")
	scripts/bash/aws-cost-report.sh $(ARGS)

k8s-edit: ## Patch live K8s object (ARGS="deploy/my-app get spec.replicas")
	python3 scripts/python/k8s_edit.py $(ARGS)
