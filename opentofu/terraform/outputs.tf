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
