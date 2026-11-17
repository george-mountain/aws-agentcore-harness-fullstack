# Optional single-host learning deployment. No inbound ports by default; use SSM.
data "aws_ssm_parameter" "ami" {
  count = var.create_host ? 1 : 0
  name  = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}
resource "aws_iam_role" "host" {
  count       = var.create_host ? 1 : 0
  name_prefix = "${var.name}-host-"
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "ec2.amazonaws.com" }
  }] })
}
resource "aws_iam_role_policy_attachment" "host_ssm" {
  count      = var.create_host ? 1 : 0
  role       = aws_iam_role.host[0].name
  policy_arn = "arn:${local.partition}:iam::aws:policy/AmazonSSMManagedInstanceCore"
}
resource "aws_iam_role_policy_attachment" "host_invoke" {
  count      = var.create_host ? 1 : 0
  role       = aws_iam_role.host[0].name
  policy_arn = aws_iam_policy.invoke.arn
}
resource "aws_iam_instance_profile" "host" {
  count       = var.create_host ? 1 : 0
  name_prefix = "${var.name}-host-"
  role        = aws_iam_role.host[0].name
}
resource "aws_s3_bucket" "deploy" {
  count         = var.create_host ? 1 : 0
  bucket_prefix = "harness-bundle-"
  force_destroy = false
}
resource "aws_s3_bucket_public_access_block" "deploy" {
  count                   = var.create_host ? 1 : 0
  bucket                  = aws_s3_bucket.deploy[0].id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}
resource "aws_s3_bucket_server_side_encryption_configuration" "deploy" {
  count  = var.create_host ? 1 : 0
  bucket = aws_s3_bucket.deploy[0].id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}
resource "aws_s3_bucket_policy" "deploy_tls" {
  count  = var.create_host ? 1 : 0
  bucket = aws_s3_bucket.deploy[0].id
  policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect    = "Deny", Principal = "*", Action = "s3:*"
    Resource  = [aws_s3_bucket.deploy[0].arn, "${aws_s3_bucket.deploy[0].arn}/*"]
    Condition = { Bool = { "aws:SecureTransport" = "false" } }
  }] })
}
resource "aws_iam_role_policy" "host_download" {
  count = var.create_host ? 1 : 0
  role  = aws_iam_role.host[0].id
  policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect = "Allow", Action = "s3:GetObject", Resource = "${aws_s3_bucket.deploy[0].arn}/releases/*"
  }] })
}
resource "aws_security_group" "host" {
  count       = var.create_host ? 1 : 0
  name_prefix = "${var.name}-host-"
  vpc_id      = var.vpc_id
  description = "Harness Studio: SSM access, optional HTTPS"
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
  dynamic "ingress" {
    for_each = var.publish_https ? [80, 443] : []
    content {
      from_port   = ingress.value
      to_port     = ingress.value
      protocol    = "tcp"
      cidr_blocks = ["0.0.0.0/0"]
    }
  }
}
resource "aws_instance" "host" {
  count                       = var.create_host ? 1 : 0
  ami                         = data.aws_ssm_parameter.ami[0].value
  instance_type               = var.instance_type
  subnet_id                   = var.public_subnet_id
  associate_public_ip_address = true
  vpc_security_group_ids      = [aws_security_group.host[0].id]
  iam_instance_profile        = aws_iam_instance_profile.host[0].name
  metadata_options {
    http_tokens                 = "required"
    http_put_response_hop_limit = 2
  }
  root_block_device {
    volume_type = "gp3"
    volume_size = 30
    encrypted   = true
  }
  user_data = <<-SCRIPT
    #!/bin/bash
    set -euo pipefail
    dnf install -y docker unzip python3
    systemctl enable --now docker
    mkdir -p /usr/local/lib/docker/cli-plugins
    curl -fSL https://github.com/docker/compose/releases/download/v2.39.4/docker-compose-linux-x86_64 -o /usr/local/lib/docker/cli-plugins/docker-compose
    chmod +x /usr/local/lib/docker/cli-plugins/docker-compose
    usermod -aG docker ec2-user
    mkdir -p /opt/harness
    chown ec2-user:ec2-user /opt/harness
  SCRIPT
  tags      = { Name = var.name }
  lifecycle {
    precondition {
      condition     = var.vpc_id != null && var.public_subnet_id != null
      error_message = "Set vpc_id and public_subnet_id for the optional host."
    }
  }
}
