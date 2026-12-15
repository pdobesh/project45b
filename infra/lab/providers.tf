terraform {
  required_version = ">= 1.17.0, < 2.0.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # Shared state bucket (PLAN.md decision S1). The bucket name holds the account ID, so it comes from
  # -backend-config: in CI from the secret ACCOUNT_ID, on the owner's machine from the gitignored
  # backend.hcl (see backend.hcl.example). Everything else is fixed here.
  #
  # workspace_key_prefix keeps the backend's workspace listing under project45b/lab/, the only prefix
  # the pipeline roles may list (PLAN.md question U8). With the default "env:" the backend would list
  # "env:/", get AccessDenied and fall back to the default workspace: it works, but every run would
  # leave a denied call in CloudTrail.
  backend "s3" {
    key                  = "project45b/lab/terraform.tfstate"
    workspace_key_prefix = "project45b/lab/env:"
    region               = "eu-north-1"
    use_lockfile         = true
    encrypt              = true
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project    = "project45b"
      Component  = "lab"
      ManagedBy  = "terraform"
      Repository = "pdobesh/project45b"
    }
  }
}
