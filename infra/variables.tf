variable "region" {
  type    = string
  default = "us-east-1"
}

variable "repo_url" {
  type        = string
  description = "Public Git URL of this repository, cloned onto the EC2 host."
  default     = "https://github.com/27-amu/insightql-text-to-sql.git"
}

variable "allowed_cidr" {
  type        = string
  description = "Your IP in CIDR form (e.g. 203.0.113.7/32). Only this address can open the UI."
}

variable "instance_type" {
  type    = string
  default = "t3.small"
}

variable "db_instance_class" {
  type    = string
  default = "db.t4g.micro"
}

variable "bedrock_chat_model" {
  type    = string
  default = "amazon.nova-lite-v1:0"
}

variable "bedrock_embed_model" {
  type    = string
  default = "amazon.titan-embed-text-v2:0"
}
