variable "region" {
  description = "The only region of this project."
  type        = string
  default     = "eu-north-1"

  validation {
    condition     = var.region == "eu-north-1"
    error_message = "Everything stays in eu-north-1 (CLAUDE.md)."
  }
}

# GitHub identifiers are public. The numeric IDs are part of the OIDC subject, so a renamed or
# re-created repository or owner is a different subject (PLAN.md decision O2).

variable "github_owner" {
  description = "GitHub owner (user) of the repository."
  type        = string
  default     = "pdobesh"
}

variable "github_owner_id" {
  description = "Numeric ID of the GitHub owner: gh api users/<owner> --jq .id"
  type        = string
  default     = "354404008"

  validation {
    condition     = can(regex("^[0-9]+$", var.github_owner_id))
    error_message = "The owner ID is a number."
  }
}

variable "github_repo" {
  description = "Repository name."
  type        = string
  default     = "project45b"
}

variable "github_repo_id" {
  description = "Numeric ID of the repository: gh api repos/<owner>/<repo> --jq .id"
  type        = string
  default     = "1497788619"

  validation {
    condition     = can(regex("^[0-9]+$", var.github_repo_id))
    error_message = "The repository ID is a number."
  }
}

variable "state_key_prefix" {
  description = "Prefix of this project's keys in the shared state bucket."
  type        = string
  default     = "project45b"
}

variable "codebuild_experiment" {
  description = "PLAN.md Phase 6 (decision L1): off, pending (connection, role, log group), connection (adds the runner project and its webhook after the console handshake), pat (token fallback, no connection)."
  type        = string
  default     = "off"

  validation {
    condition     = contains(["off", "pending", "connection", "pat"], var.codebuild_experiment)
    error_message = "codebuild_experiment is one of off, pending, connection, pat."
  }
}
