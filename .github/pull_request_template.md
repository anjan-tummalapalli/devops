## Summary

<!-- What does this PR change and why? Link related issues. -->

## Type of change

- [ ] Bug fix
- [ ] New feature
- [ ] CI/CD pipeline change
- [ ] Infrastructure (Terraform/k8s)
- [ ] Documentation
- [ ] Dependency update

## Testing

<!-- How was this tested? Commands run, manual verification, screenshots. -->

- [ ] `docker compose -f docker/docker-compose.yml config` validates
- [ ] YAML manifests parse (`kubectl apply --dry-run=client -f k8s/`)
- [ ] CI pipeline passes on this branch

## Checklist

- [ ] No secrets or credentials committed
- [ ] README updated if behavior/config changed
- [ ] `trivy/.trivyignore` / policy exceptions justified in comments
