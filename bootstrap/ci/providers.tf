terraform {
  required_version = ">= 1.17.0, < 2.0.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # Shared state bucket, key project45b/bootstrap-ci/terraform.tfstate (PLAN.md decision S1).
  # The values are in the gitignored backend.hcl; see backend.hcl.example. Every role this root
  # creates is explicitly denied access to that key.
  backend "s3" {}
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project    = "project45b"
      Component  = "bootstrap-ci"
      ManagedBy  = "terraform"
      Repository = "${var.github_owner}/${var.github_repo}"
    }
  }
}
