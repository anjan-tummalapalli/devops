# ---------------------------------------------------------------------------
# Optional AWS add-on modules — all disabled by default.
# Flip the matching enable_* variable to true and set the required inputs.
# ---------------------------------------------------------------------------

# ACM certificate for ALB / CloudFront TLS termination
module "acm_certificate" {
  count = var.enable_acm_certificate ? 1 : 0

  source  = "terraform-aws-modules/acm/aws"
  version = "~> 6.3"

  domain_name       = var.domain_name
  zone_id           = var.enable_route53 ? module.route53_zone[0].route53_zone_zone_id[var.hosted_zone_name] : null
  validation_method = "DNS"
}

# Route53 public hosted zone + ALB alias record
module "route53_zone" {
  count = var.enable_route53 ? 1 : 0

  source  = "terraform-aws-modules/route53/aws//modules/zones"
  version = "~> 5.0"

  zones = {
    (var.hosted_zone_name) = {
      name    = var.hosted_zone_name
      comment = "Managed by Terraform"
    }
  }
}

# Alias A record for the ALB (created only when both addons are enabled)
module "route53_records" {
  count = var.enable_route53 && var.enable_alb ? 1 : 0

  source  = "terraform-aws-modules/route53/aws//modules/records"
  version = "~> 5.0"

  zone_name = var.hosted_zone_name

  records = [{
    name = var.domain_name
    type = "A"
    alias = {
      name                   = module.alb[0].dns_name
      zone_id                = module.alb[0].zone_id
      evaluate_target_health = true
    }
  }]
}

# Application secrets (DATABASE_URL, API keys, etc.)
module "app_secret" {
  count = var.enable_secrets_manager ? 1 : 0

  source  = "terraform-aws-modules/secrets-manager/aws"
  version = "~> 2.2"

  name        = var.app_secret_name
  description = "Application secrets for ${var.app_secret_name}"
  secret_string = jsonencode({
    DATABASE_URL = var.database_url
    API_KEY      = var.api_key
  })
}

# CloudWatch dashboard (native resource — the module has no dashboard submodule)
resource "aws_cloudwatch_dashboard" "app" {
  count = var.enable_cloudwatch_alarms ? 1 : 0

  dashboard_name = "${var.cluster_name}-overview"

  dashboard_body = jsonencode({
    widgets = [
      {
        type   = "metric"
        x      = 0
        y      = 0
        width  = 12
        height = 6
        properties = {
          metrics = [
            ["AWS/EC2", "CPUUtilization", "InstanceId", module.ec2_app.id]
          ]
          period = 300
          stat   = "Average"
          region = var.aws_region
          title  = "EC2 CPU Utilization"
        }
      }
    ]
  })
}

# EC2 CPU alarm (>80% for 5 minutes)
module "cloudwatch_ec2_cpu_alarm" {
  count = var.enable_cloudwatch_alarms ? 1 : 0

  source  = "terraform-aws-modules/cloudwatch/aws//modules/metric-alarm"
  version = "~> 5.0"

  alarm_name          = "${var.cluster_name}-ec2-cpu-high"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 5
  metric_name         = "CPUUtilization"
  namespace           = "AWS/EC2"
  period              = 60
  statistic           = "Average"
  threshold           = 80
  alarm_description   = "EC2 CPU > 80% for 5 minutes"
  treat_missing_data  = "notBreaching"
  dimensions = {
    InstanceId = module.ec2_app.id
  }
  alarm_actions = var.alarm_sns_topic_arn != "" ? [var.alarm_sns_topic_arn] : []
}

# ALB 5XX alarm (>10 errors/min for 3 minutes)
module "cloudwatch_alb_5xx_alarm" {
  count = var.enable_cloudwatch_alarms && var.enable_alb ? 1 : 0

  source  = "terraform-aws-modules/cloudwatch/aws//modules/metric-alarm"
  version = "~> 5.0"

  alarm_name          = "${var.cluster_name}-alb-5xx"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 3
  metric_name         = "HTTPCode_ELB_5XX_Count"
  namespace           = "AWS/ApplicationELB"
  period              = 60
  statistic           = "Sum"
  threshold           = 10
  alarm_description   = "ALB returning >10 5XX/min"
  treat_missing_data  = "notBreaching"
  dimensions = {
    LoadBalancer = module.alb[0].arn_suffix
  }
  alarm_actions = var.alarm_sns_topic_arn != "" ? [var.alarm_sns_topic_arn] : []
}

# Internet-facing Application Load Balancer for the app
module "alb" {
  count = var.enable_alb ? 1 : 0

  source  = "terraform-aws-modules/alb/aws"
  version = "~> 9.0"

  name               = "${var.cluster_name}-alb"
  load_balancer_type = "application"
  vpc_id             = module.vpc.vpc_id
  subnets            = module.vpc.public_subnets
  security_group_ingress_rules = {
    http = {
      from_port   = 80
      to_port     = 80
      ip_protocol = "tcp"
      cidr_ipv4   = var.alb_ingress_cidr
    }
    https = {
      from_port   = 443
      to_port     = 443
      ip_protocol = "tcp"
      cidr_ipv4   = var.alb_ingress_cidr
    }
  }

  listeners = {
    http = {
      port     = 80
      protocol = "HTTP"
    }
    https = var.enable_acm_certificate ? {
      port            = 443
      protocol        = "HTTPS"
      certificate_arn = module.acm_certificate[0].acm_certificate_arn
      ssl_policy      = "ELBSecurityPolicy-TLS13-1-2-2021-06"
    } : null
  }

  target_groups = {
    app = {
      name         = "${var.cluster_name}-app-tg"
      backend_port = var.ec2_app_port
      targets = {
        ec2 = {
          target_id = module.ec2_app.id
          port      = var.ec2_app_port
        }
      }
    }
  }
}

# RDS PostgreSQL instance (optional — app currently uses docker-compose locally)
module "rds" {
  count = var.enable_rds ? 1 : 0

  source  = "terraform-aws-modules/rds/aws"
  version = "~> 7.2"

  identifier = "${var.cluster_name}-db"

  engine               = "postgres"
  engine_version       = "16.3"
  family               = "postgres16"
  major_engine_version = "16"
  instance_class       = var.db_instance_class

  allocated_storage     = 20
  max_allocated_storage = 100
  storage_encrypted     = true

  db_name  = var.db_name
  username = var.db_username
  manage_master_user_password = false
  password_wo                = var.db_password
  port                       = 5432

  vpc_security_group_ids = [aws_security_group.ec2_app.id]
  subnet_ids             = module.vpc.private_subnets

  multi_az                = false
  publicly_accessible     = false
  deletion_protection     = true
  backup_retention_period = 7

  performance_insights_enabled = true
}

# AWS Backup vault + daily plan for EC2 + RDS (native resources —
# no terraform-aws-modules/backup module exists)
resource "aws_backup_vault" "app" {
  count = var.enable_backup ? 1 : 0

  name = var.backup_vault_name
}

resource "aws_backup_plan" "daily" {
  count = var.enable_backup ? 1 : 0

  name = "${var.cluster_name}-daily"

  rule {
    rule_name         = "daily"
    target_vault_name = aws_backup_vault.app[0].name
    schedule          = "cron(0 5 ? * * *)"

    lifecycle {
      delete_after = 30
    }
  }
}

resource "aws_backup_selection" "ec2" {
  count = var.enable_backup ? 1 : 0

  iam_role_arn = aws_iam_role.backup[0].arn
  name         = "${var.cluster_name}-ec2"
  plan_id      = aws_backup_plan.daily[0].id

  resources = [module.ec2_app.id]
}

resource "aws_backup_selection" "rds" {
  count = var.enable_backup && var.enable_rds ? 1 : 0

  iam_role_arn = aws_iam_role.backup[0].arn
  name         = "${var.cluster_name}-rds"
  plan_id      = aws_backup_plan.daily[0].id

  resources = [module.rds[0].db_instance_arn]
}

resource "aws_iam_role" "backup" {
  count = var.enable_backup ? 1 : 0

  name = "${var.cluster_name}-backup-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "backup.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy_attachment" "backup" {
  count = var.enable_backup ? 1 : 0

  role       = aws_iam_role.backup[0].name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSBackupServiceRolePolicyForBackup"
}

# ---------------------------------------------------------------------------
# Additional commonly-used AWS service modules (all opt-in via enable_* flags)
# ---------------------------------------------------------------------------

# SNS topic for application alerts/notifications
module "sns_topic" {
  count = var.enable_sns ? 1 : 0

  source  = "terraform-aws-modules/sns/aws"
  version = "~> 6.0"

  name         = "${var.cluster_name}-alerts"
  display_name = "${var.cluster_name} application alerts"
}

# SQS queue + dead-letter queue for async workloads
module "sqs_queue" {
  count = var.enable_sqs ? 1 : 0

  source  = "terraform-aws-modules/sqs/aws"
  version = "~> 4.0"

  name = var.sqs_queue_name != "" ? var.sqs_queue_name : "${var.cluster_name}-queue"

  visibility_timeout_seconds = 30
  message_retention_seconds  = 345600 # 4 days
  receive_wait_time_seconds  = 20     # long polling
  sqs_managed_sse_enabled    = true

  create_dlq     = true
  dlq_name       = "${var.cluster_name}-queue-dlq"
  redrive_policy = { maxReceiveCount = 5 }
}

# DynamoDB table (PAY_PER_REQUEST, PITR, encryption)
module "dynamodb_table" {
  count = var.enable_dynamodb ? 1 : 0

  source  = "terraform-aws-modules/dynamodb-table/aws"
  version = "~> 4.0"

  name         = var.dynamodb_table_name != "" ? var.dynamodb_table_name : "${var.cluster_name}-table"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = var.dynamodb_hash_key

  attributes = [
    { name = var.dynamodb_hash_key, type = "S" }
  ]

  point_in_time_recovery_enabled = true
  server_side_encryption_enabled = true
}

# ElastiCache Redis replication group in the VPC private subnets
module "elasticache" {
  count = var.enable_elasticache ? 1 : 0

  source  = "terraform-aws-modules/elasticache/aws"
  version = "~> 1.0"

  replication_group_id = "${var.cluster_name}-redis"
  description          = "Redis cache for ${var.cluster_name}"

  engine         = "redis"
  engine_version = var.elasticache_engine_version
  node_type      = var.elasticache_node_type

  create_subnet_group        = true
  subnet_ids                 = module.vpc.private_subnets
  security_group_ids         = [aws_security_group.ec2_app.id]
  transit_encryption_enabled = true
  auth_token                 = var.elasticache_auth_token
  at_rest_encryption_enabled = true

  create_replication_group   = true
  num_cache_clusters         = 1
  automatic_failover_enabled = false
  apply_immediately          = true
}

# Lambda function (package supplied via S3 — see lambda_s3_package)
module "lambda_function" {
  count = var.enable_lambda ? 1 : 0

  source  = "terraform-aws-modules/lambda/aws"
  version = "~> 7.0"

  function_name = var.lambda_function_name != "" ? var.lambda_function_name : "${var.cluster_name}-fn"
  runtime       = var.lambda_runtime
  handler       = var.lambda_handler
  timeout       = 30
  memory_size   = 256

  s3_existing_package = length(var.lambda_s3_package) > 0 ? var.lambda_s3_package : null
  store_on_s3         = false

  environment_variables = var.lambda_environment_variables
}

# EFS file system with mount targets in each private subnet
module "efs" {
  count = var.enable_efs ? 1 : 0

  source  = "terraform-aws-modules/efs/aws"
  version = "~> 1.0"

  name             = "${var.cluster_name}-efs"
  performance_mode = "generalPurpose"
  throughput_mode  = "bursting"
  encrypted        = true

  mount_targets = {
    for subnet_id in module.vpc.private_subnets : subnet_id => {
      subnet_id = subnet_id
    }
  }
}

# IAM role assumable by EC2 (attach policies via custom_role_policy_arns)
module "app_iam_role" {
  count = var.enable_app_iam_role ? 1 : 0

  source  = "terraform-aws-modules/iam/aws//modules/iam-assumable-role"
  version = "~> 5.0"

  role_name               = "${var.cluster_name}-app-role"
  trusted_role_services   = ["ec2.amazonaws.com"]
  custom_role_policy_arns = var.app_role_policy_arns
}

# SSM Parameter Store entry for shared app config
module "ssm_parameter" {
  count = var.enable_ssm_parameter ? 1 : 0

  source  = "terraform-aws-modules/ssm-parameter/aws"
  version = "~> 1.0"

  name  = "/${var.cluster_name}/app/config"
  type  = "String"
  value = jsonencode(var.ssm_parameter_values)
}

# CloudWatch log group for application logs
module "app_log_group" {
  count = var.enable_log_group ? 1 : 0

  source  = "terraform-aws-modules/cloudwatch/aws//modules/log-group"
  version = "~> 5.0"

  name              = "/${var.cluster_name}/app"
  retention_in_days = var.log_retention_days
}
