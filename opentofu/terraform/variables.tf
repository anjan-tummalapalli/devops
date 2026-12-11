variable "aws_region" {
  description = "AWS region for ECR, EKS, EC2, and S3 resources"
  type        = string
  default     = "us-east-1"
}

variable "ecr_repository_name" {
  description = "Name of the Amazon ECR repository"
  type        = string
  default     = "my-app"
}

variable "cluster_name" {
  description = "Name of the Amazon EKS cluster"
  type        = string
  default     = "my-eks-cluster"
}

variable "cluster_version" {
  description = "Kubernetes version for EKS"
  type        = string
  default     = "1.30"
}

variable "vpc_cidr" {
  description = "CIDR block for the EKS/EC2 VPC"
  type        = string
  default     = "10.0.0.0/16"
}

variable "availability_zones" {
  description = "Availability zones for subnets"
  type        = list(string)
  default     = ["us-east-1a", "us-east-1b"]
}

variable "private_subnets" {
  description = "Private subnet CIDRs for EKS nodes and EC2 instances"
  type        = list(string)
  default     = ["10.0.1.0/24", "10.0.2.0/24"]
}

variable "public_subnets" {
  description = "Public subnet CIDRs for load balancers"
  type        = list(string)
  default     = ["10.0.101.0/24", "10.0.102.0/24"]
}

variable "node_instance_types" {
  description = "EC2 instance types for EKS managed node group"
  type        = list(string)
  default     = ["t3.medium"]
}

variable "node_min_size" {
  type    = number
  default = 2
}

variable "node_max_size" {
  type    = number
  default = 5
}

variable "node_desired_size" {
  type    = number
  default = 2
}

variable "s3_bucket_name" {
  description = "Globally unique S3 bucket name for deployment artifacts"
  type        = string
  default     = "my-app-deploy-bucket-123456789012"
}

variable "ec2_name" {
  description = "Name tag for the EC2 application instance"
  type        = string
  default     = "my-app-ec2"
}

variable "ec2_instance_type" {
  description = "EC2 instance type for the application server"
  type        = string
  default     = "t3.small"
}

variable "ec2_app_port" {
  description = "Port the EC2 application listens on (used by ALB target group)"
  type        = number
  default     = 8080
}

# ---- Optional add-on modules (opentofu/terraform/addons.tf) ----

variable "enable_acm_certificate" {
  description = "Create an ACM certificate for ALB/CloudFront TLS"
  type        = bool
  default     = false
}

variable "enable_route53" {
  description = "Create a Route53 hosted zone (and ALB alias when enabled)"
  type        = bool
  default     = false
}

variable "domain_name" {
  description = "Domain name for ACM cert and Route53 records"
  type        = string
  default     = ""
}

variable "hosted_zone_name" {
  description = "Route53 hosted zone name (e.g. example.com)"
  type        = string
  default     = ""
}

variable "enable_secrets_manager" {
  description = "Create a Secrets Manager secret for app credentials"
  type        = bool
  default     = false
}

variable "app_secret_name" {
  description = "Name of the Secrets Manager secret"
  type        = string
  default     = "my-app/secrets"
}

variable "database_url" {
  description = "Database connection string stored in Secrets Manager"
  type        = string
  sensitive   = true
  default     = ""
}

variable "api_key" {
  description = "API key stored in Secrets Manager"
  type        = string
  sensitive   = true
  default     = ""
}

variable "enable_cloudwatch_alarms" {
  description = "Create CloudWatch alarms and a dashboard"
  type        = bool
  default     = false
}

variable "alarm_sns_topic_arn" {
  description = "SNS topic ARN for CloudWatch alarm actions (empty = no actions)"
  type        = string
  default     = ""
}

variable "enable_alb" {
  description = "Create an internet-facing Application Load Balancer"
  type        = bool
  default     = false
}

variable "alb_ingress_cidr" {
  description = "CIDR allowed to reach the ALB"
  type        = string
  default     = "0.0.0.0/0"
}

# NOTE: no WAFv2 module — terraform-aws-modules/wafv2 requires the AWS
# provider v6 while the EKS module pins < 6.0. Use the community
# umotif/aws-waf-webaclv2 module or native aws_wafv2_* resources if needed.

variable "enable_rds" {
  description = "Create an RDS PostgreSQL instance"
  type        = bool
  default     = false
}

variable "db_name" {
  description = "Initial database name for RDS"
  type        = string
  default     = "myapp"
}

variable "db_username" {
  description = "Master username for RDS"
  type        = string
  default     = "myapp"
}

variable "db_password" {
  description = "Master password for RDS"
  type        = string
  sensitive   = true
  default     = ""
}

variable "db_instance_class" {
  description = "RDS instance class"
  type        = string
  default     = "db.t3.micro"
}

variable "enable_backup" {
  description = "Create an AWS Backup plan for EC2/RDS"
  type        = bool
  default     = false
}

variable "backup_vault_name" {
  description = "AWS Backup vault name"
  type        = string
  default     = "my-app-backup-vault"
}

variable "enable_sns" {
  description = "Create an SNS topic for application alerts"
  type        = bool
  default     = false
}

variable "enable_sqs" {
  description = "Create an SQS queue with a dead-letter queue"
  type        = bool
  default     = false
}

variable "sqs_queue_name" {
  description = "SQS queue name (defaults to <cluster_name>-queue)"
  type        = string
  default     = ""
}

variable "enable_dynamodb" {
  description = "Create a DynamoDB table"
  type        = bool
  default     = false
}

variable "dynamodb_table_name" {
  description = "DynamoDB table name (defaults to <cluster_name>-table)"
  type        = string
  default     = ""
}

variable "dynamodb_hash_key" {
  description = "DynamoDB partition key attribute name"
  type        = string
  default     = "id"
}

variable "enable_elasticache" {
  description = "Create an ElastiCache Redis replication group"
  type        = bool
  default     = false
}

variable "elasticache_node_type" {
  description = "ElastiCache node type"
  type        = string
  default     = "cache.t3.micro"
}

variable "elasticache_engine_version" {
  description = "ElastiCache Redis engine version"
  type        = string
  default     = "7.1"
}

variable "elasticache_auth_token" {
  description = "Auth token for ElastiCache (required when transit encryption is on)"
  type        = string
  sensitive   = true
  default     = null
}

variable "enable_lambda" {
  description = "Create a Lambda function (package must be provided via lambda_s3_package)"
  type        = bool
  default     = false
}

variable "lambda_function_name" {
  description = "Lambda function name (defaults to <cluster_name>-fn)"
  type        = string
  default     = ""
}

variable "lambda_runtime" {
  description = "Lambda runtime"
  type        = string
  default     = "python3.12"
}

variable "lambda_handler" {
  description = "Lambda handler"
  type        = string
  default     = "app.handler"
}

variable "lambda_s3_package" {
  description = "Existing Lambda deployment package in S3: { bucket, key, version? }"
  type        = map(string)
  default     = {}
}

variable "lambda_environment_variables" {
  description = "Environment variables for the Lambda function"
  type        = map(string)
  default     = {}
}

variable "enable_efs" {
  description = "Create an EFS file system with mount targets"
  type        = bool
  default     = false
}

variable "enable_app_iam_role" {
  description = "Create an IAM role assumable by EC2 for the application"
  type        = bool
  default     = false
}

variable "app_role_policy_arns" {
  description = "Managed policy ARNs to attach to the app IAM role"
  type        = list(string)
  default     = []
}

variable "enable_ssm_parameter" {
  description = "Create an SSM Parameter Store entry for app config"
  type        = bool
  default     = false
}

variable "ssm_parameter_values" {
  description = "Key/value map stored as JSON in the SSM parameter"
  type        = map(string)
  default     = {}
}

variable "enable_log_group" {
  description = "Create a CloudWatch log group for application logs"
  type        = bool
  default     = false
}

variable "log_retention_days" {
  description = "CloudWatch log retention in days"
  type        = number
  default     = 30
}
