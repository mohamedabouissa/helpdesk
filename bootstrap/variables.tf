variable "region" {
  description = "AWS region for the project"
  type        = string
  default     = "us-east-1"
}

variable "github_repo" {
  description = "GitHub repository allowed to deploy, as owner/name (for example mabouissa/helpdesk)"
  type        = string
}

variable "github_sub_prefix" {
  type = string
}
