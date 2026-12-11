output "ecr_repository_url" {
  description = "Amazon ECR repository URL"
  value       = module.ecr.repository_url
}

output "eks_cluster_name" {
  description = "Amazon EKS cluster name"
  value       = module.eks.cluster_name
}

output "eks_cluster_endpoint" {
  description = "Amazon EKS control plane endpoint"
  value       = module.eks.cluster_endpoint
}

output "s3_deploy_bucket_name" {
  description = "Amazon S3 deployment bucket name"
  value       = module.s3_deploy_bucket.s3_bucket_id
}

output "ec2_instance_id" {
  description = "Amazon EC2 application instance ID"
  value       = module.ec2_app.id
}

# ---- Optional add-on outputs (empty when module disabled) ----

output "acm_certificate_arn" {
  description = "ACM certificate ARN (when enable_acm_certificate)"
  value       = try(module.acm_certificate[0].acm_certificate_arn, null)
}

output "route53_nameservers" {
  description = "Route53 hosted zone name servers (when enable_route53)"
  value       = try(module.route53_zone[0].route53_zone_name_servers[var.hosted_zone_name], null)
}

output "app_secret_arn" {
  description = "Secrets Manager secret ARN (when enable_secrets_manager)"
  value       = try(module.app_secret[0].secret_arn, null)
}

output "alb_dns_name" {
  description = "ALB DNS name (when enable_alb)"
  value       = try(module.alb[0].dns_name, null)
}

output "rds_endpoint" {
  description = "RDS instance endpoint (when enable_rds)"
  value       = try(module.rds[0].db_instance_address, null)
}

output "backup_vault_name" {
  description = "AWS Backup vault name (when enable_backup)"
  value       = try(aws_backup_vault.app[0].name, null)
}
