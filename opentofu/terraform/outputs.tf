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

output "sns_topic_arn" {
  description = "SNS topic ARN (when enable_sns)"
  value       = try(module.sns_topic[0].topic_arn, null)
}

output "sqs_queue_url" {
  description = "SQS queue URL (when enable_sqs)"
  value       = try(module.sqs_queue[0].queue_url, null)
}

output "sqs_dlq_arn" {
  description = "SQS dead-letter queue ARN (when enable_sqs)"
  value       = try(module.sqs_queue[0].dead_letter_queue_arn, null)
}

output "dynamodb_table_arn" {
  description = "DynamoDB table ARN (when enable_dynamodb)"
  value       = try(module.dynamodb_table[0].dynamodb_table_arn, null)
}

output "elasticache_primary_endpoint" {
  description = "ElastiCache primary endpoint (when enable_elasticache)"
  value       = try(module.elasticache[0].replication_group_primary_endpoint_address, null)
}

output "lambda_function_arn" {
  description = "Lambda function ARN (when enable_lambda)"
  value       = try(module.lambda_function[0].lambda_function_arn, null)
}

output "efs_dns_name" {
  description = "EFS DNS name (when enable_efs)"
  value       = try(module.efs[0].dns_name, null)
}

output "app_iam_role_arn" {
  description = "Application IAM role ARN (when enable_app_iam_role)"
  value       = try(module.app_iam_role[0].iam_role_arn, null)
}

output "ssm_parameter_arn" {
  description = "SSM parameter ARN (when enable_ssm_parameter)"
  value       = try(module.ssm_parameter[0].ssm_parameter_arn, null)
}

output "cloudwatch_log_group_name" {
  description = "CloudWatch log group name (when enable_log_group)"
  value       = try(module.app_log_group[0].cloudwatch_log_group_name, null)
}

output "cloudwatch_dashboard_name" {
  description = "CloudWatch dashboard name (when enable_cloudwatch_alarms)"
  value       = try(aws_cloudwatch_dashboard.app[0].dashboard_name, null)
}
