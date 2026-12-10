# Packer template — build an Amazon Linux 2023 AMI with Docker and
# Node.js preinstalled for the standalone EC2 deployment target.
# Usage: packer init app.pkr.hcl && packer build app.pkr.hcl

packer {
  required_plugins {
    amazon = {
      version = ">= 1.3.0"
      source  = "github.com/hashicorp/amazon"
    }
  }
}

variable "aws_region" {
  type    = string
  default = "us-east-1"
}

variable "instance_type" {
  type    = string
  default = "t3.micro" # free-tier eligible
}

source "amazon-ebs" "app" {
  ami_name      = "devops-app-{{timestamp}}"
  instance_type = var.instance_type
  region        = var.aws_region
  ssh_username  = "ec2-user"

  source_ami_filter {
    filters = {
      name                = "al2023-ami-2023*-x86_64"
      root-device-type    = "ebs"
      virtualization-type = "hvm"
    }
    most_recent = true
    owners      = ["amazon"]
  }

  launch_block_device_mappings {
    device_name           = "/dev/xvda"
    volume_size           = 20
    volume_type           = "gp3"
    delete_on_termination = true
    encrypted             = true
  }

  tags = {
    Name        = "devops-app-ami"
    Environment = "dev"
    ManagedBy   = "packer"
  }
}

build {
  sources = ["source.amazon-ebs.app"]

  provisioner "shell" {
    inline = [
      "set -euxo pipefail",
      "sudo dnf update -y",
      "sudo dnf install -y docker git jq",
      "sudo systemctl enable --now docker",
      "sudo usermod -aG docker ec2-user || true",
      # Node.js 20 via NodeSource (adjust major version as needed)
      "curl -fsSL https://rpm.nodesource.com/setup_20.x | sudo bash -",
      "sudo dnf install -y nodejs",
      # App user + directory used by the SSM deploy scripts
      "sudo useradd -r -s /sbin/nologin appuser || true",
      "sudo mkdir -p /opt/my-app",
      "sudo chown -R appuser:appuser /opt/my-app",
    ]
  }

  post-processor "manifest" {
    output     = "manifest.json"
    strip_path = true
  }
}
