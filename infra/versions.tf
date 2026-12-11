terraform {
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.90"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.4"
    }
  }

  # Partial config: bucket comes from backend.hcl (local) or -backend-config (pipeline).
  # use_lockfile = S3-native state locking, no DynamoDB lock table needed.
  backend "s3" {
    key          = "helpdesk/terraform.tfstate"
    region       = "us-east-1"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = {
      Project   = var.project
      ManagedBy = "terraform"
      Course    = "CSCI-E90"
    }
  }
}
