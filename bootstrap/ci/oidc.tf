# GitHub Actions jobs log in to AWS with a short-lived OIDC token (tools/oidc_env.sh). GitHub
# holds no AWS key. Each role trusts exact claims only, all under StringEquals.

data "aws_caller_identity" "current" {}

# Owned by projekt41/bootstrap: an account has one provider per URL (PLAN.md decision O1). Read here,
# never created; every role below is denied changes to it (policies.tf).
data "aws_iam_openid_connect_provider" "github" {
  url = "https://${local.oidc_host}"

  lifecycle {
    postcondition {
      condition     = contains(self.client_id_list, "sts.amazonaws.com")
      error_message = "The GitHub OIDC provider does not list the audience sts.amazonaws.com."
    }
  }
}

locals {
  account_id = data.aws_caller_identity.current.account_id
  oidc_host  = "token.actions.githubusercontent.com"

  # Default subject format of this repository, with numeric IDs (read from
  # repos/<owner>/<repo>/actions/oidc/customization/sub on 2026-12-15: use_default, immutable).
  sub_prefix = "repo:${var.github_owner}@${var.github_owner_id}/${var.github_repo}@${var.github_repo_id}:"

  # Claims each role requires, besides aud = sts.amazonaws.com. A list means "any of".
  #
  # `workflow` is the workflow's `name:`. tools/check_workflows.py ties it to the file name, so on
  # main it names a reviewed file. On a pull request the branch's own file runs, so there it only
  # guards against mistakes. `job_workflow_ref` (file and ref) would be stronger. GitHub's claim
  # reference describes it for reusable workflows only, so it is not used until Phase 3 has seen it in
  # a real token of this repository (PLAN.md question Q4). An absent claim would lock the role out.
  #
  # `ref` keeps rl-ci-apply on main even if the branch rule of environment lab were loosened
  # (question Q3).
  trusted_claims = {
    "rl-ci-plan" = {
      sub      = ["${local.sub_prefix}pull_request", "${local.sub_prefix}ref:refs/heads/main"]
      workflow = ["terraform-plan", "terraform-apply", "drift"]
    }
    "rl-ci-apply" = {
      sub      = ["${local.sub_prefix}environment:lab"]
      workflow = ["terraform-apply"]
      ref      = ["refs/heads/main"]
    }
  }

  role_descriptions = {
    "rl-ci-plan"  = "GitHub Actions (project45b): plan infra/lab, read the lab, state lock, upload plan files."
    "rl-ci-apply" = "GitHub Actions (project45b) in environment lab: apply infra/lab after the owner's approval."
  }
}

resource "aws_iam_role" "ci" {
  for_each = local.trusted_claims

  name                 = each.key
  path                 = "/rl/ci/"
  description          = local.role_descriptions[each.key]
  max_session_duration = 3600

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "GitHubActionsOidc"
        Effect    = "Allow"
        Principal = { Federated = data.aws_iam_openid_connect_provider.github.arn }
        Action    = "sts:AssumeRoleWithWebIdentity"
        Condition = {
          StringEquals = merge(
            { "${local.oidc_host}:aud" = "sts.amazonaws.com" },
            { for claim, values in each.value : "${local.oidc_host}:${claim}" => values },
          )
        }
      },
    ]
  })
}
