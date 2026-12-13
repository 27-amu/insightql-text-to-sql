terraform {
  required_version = ">= 1.5"
  required_providers {
    aws    = { source = "hashicorp/aws", version = "~> 5.0" }
    random = { source = "hashicorp/random", version = "~> 3.6" }
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { project = "insightql", managed-by = "terraform" }
  }
}

data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
}

data "aws_ssm_parameter" "al2023" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

# ---------------- Secrets (never hard-coded, never in user data) ----------------
resource "random_password" "admin" {
  length  = 24
  special = false
}

resource "random_password" "reader" {
  length  = 24
  special = false
}

resource "aws_ssm_parameter" "admin_password" {
  name  = "/insightql/db/admin_password"
  type  = "SecureString"
  value = random_password.admin.result
}

resource "aws_ssm_parameter" "reader_password" {
  name  = "/insightql/db/reader_password"
  type  = "SecureString"
  value = random_password.reader.result
}

# ---------------- Network: only the UI port is public, DB only reachable from the app ----------------
resource "aws_security_group" "app" {
  name        = "insightql-app"
  description = "Streamlit UI"
  vpc_id      = data.aws_vpc.default.id

  ingress {
    description = "Streamlit"
    from_port   = 8501
    to_port     = 8501
    protocol    = "tcp"
    cidr_blocks = [var.allowed_cidr]
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_security_group" "db" {
  name        = "insightql-db"
  description = "PostgreSQL from the app instance only"
  vpc_id      = data.aws_vpc.default.id

  ingress {
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.app.id]
  }
}

# ---------------- Amazon RDS for PostgreSQL ----------------
resource "aws_db_subnet_group" "db" {
  name       = "insightql"
  subnet_ids = data.aws_subnets.default.ids
}

resource "aws_db_instance" "postgres" {
  identifier              = "insightql"
  engine                  = "postgres"
  engine_version          = "16"
  instance_class          = var.db_instance_class
  allocated_storage       = 20
  storage_type            = "gp3"
  storage_encrypted       = true
  db_name                 = "insightql"
  username                = "insightql_admin"
  password                = random_password.admin.result
  db_subnet_group_name    = aws_db_subnet_group.db.name
  vpc_security_group_ids  = [aws_security_group.db.id]
  publicly_accessible     = false
  backup_retention_period = 1
  skip_final_snapshot     = true
  apply_immediately       = true
}

# ---------------- EC2 app host (FastAPI + Streamlit containers) ----------------
data "aws_iam_policy_document" "assume_ec2" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "app" {
  name               = "insightql-app"
  assume_role_policy = data.aws_iam_policy_document.assume_ec2.json
}

resource "aws_iam_role_policy_attachment" "ssm_core" {
  role       = aws_iam_role.app.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore" # shell access via Session Manager, no SSH
}

data "aws_iam_policy_document" "app" {
  statement {
    actions   = ["ssm:GetParameter"]
    resources = [aws_ssm_parameter.admin_password.arn, aws_ssm_parameter.reader_password.arn]
  }
  statement {
    actions   = ["bedrock:InvokeModel"]
    resources = ["arn:aws:bedrock:*::foundation-model/*", "arn:aws:bedrock:*:*:inference-profile/*"]
  }
}

resource "aws_iam_role_policy" "app" {
  role   = aws_iam_role.app.id
  policy = data.aws_iam_policy_document.app.json
}

resource "aws_iam_instance_profile" "app" {
  name = "insightql-app"
  role = aws_iam_role.app.name
}

resource "aws_instance" "app" {
  ami                    = data.aws_ssm_parameter.al2023.value
  instance_type          = var.instance_type
  subnet_id              = data.aws_subnets.default.ids[0]
  vpc_security_group_ids = [aws_security_group.app.id]
  iam_instance_profile   = aws_iam_instance_profile.app.name

  # Hop limit 2 lets Docker containers reach the instance role credentials (IMDSv2).
  metadata_options {
    http_tokens                 = "required"
    http_put_response_hop_limit = 2
  }

  root_block_device {
    volume_size = 30
    volume_type = "gp3"
    encrypted   = true
  }

  user_data = templatefile("${path.module}/user_data.sh.tftpl", {
    region         = var.region
    repo_url       = var.repo_url
    db_host        = aws_db_instance.postgres.address
    admin_user     = aws_db_instance.postgres.username
    admin_param    = aws_ssm_parameter.admin_password.name
    reader_param   = aws_ssm_parameter.reader_password.name
    chat_model     = var.bedrock_chat_model
    embed_model    = var.bedrock_embed_model
  })
  user_data_replace_on_change = true

  tags = { Name = "insightql-app" }
}
