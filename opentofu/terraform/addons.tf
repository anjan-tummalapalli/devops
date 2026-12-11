# ---------------------------------------------------------------------------
# Optional AWS add-on modules — all disabled by default.
# Flip the matching enable_* variable to true and set the required inputs.
# ---------------------------------------------------------------------------

# ACM certificate for ALB / CloudFront TLS termination
module "acm_certificate" {
  count = var.enable_acm_certificate ? 1 : 0

  source  = "terraform-aws-modules/acm/aws"
  version = "~> 5.0"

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
  version = "~> 1.0"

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
  version = "~> 6.0"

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
  password = var.db_password
  port     = 5432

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
