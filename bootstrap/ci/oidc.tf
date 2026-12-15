# GitHub Actions jobs log in to AWS with a short-lived OIDC token (tools/oidc_env.sh). GitHub
# holds no AWS key. Each role trusts exact claims only, all under StringEquals, no wildcards.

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

  workflows = "${var.github_owner}/${var.github_repo}/.github/workflows"

  # Role -> trust statement (Sid) -> claims it requires besides aud = sts.amazonaws.com, all under
  # StringEquals. A list means "any of". A role can be assumed if any one statement matches.
  #
  # On main only reviewed, merged files run, so the main and lab statements pin the exact workflow
  # file and ref with `job_workflow_ref`. The first plan run (PLAN.md question Q4) showed that the
  # tokens of this repository's plain workflows carry it, for example
  # "pdobesh/project45b/.github/workflows/terraform-plan.yml@refs/pull/3/merge".
  #
  # A pull request runs the branch's own workflow file, which its author can change, so pinning the
  # file there would add nothing (and its ref, refs/pull/<n>/merge, would need StringLike). The pull
  # request statement requires `workflow` (the `name:`) instead: it keeps the other workflows' runs on a
  # pull request away from the role, and tools/check_workflows.py ties the name to the file.
  #
  # `ref` keeps rl-ci-apply on main even if the branch rule of environment lab were loosened
  # (question Q3).
  trust = {
    "rl-ci-plan" = {
      PullRequest = {
        sub      = ["${local.sub_prefix}pull_request"]
        workflow = ["terraform-plan"]
      }
      Main = {
        sub = ["${local.sub_prefix}ref:refs/heads/main"]
        job_workflow_ref = [
          "${local.workflows}/terraform-apply.yml@refs/heads/main",
          "${local.workflows}/drift.yml@refs/heads/main",
        ]
      }
    }
    "rl-ci-apply" = {
      LabEnvironment = {
        sub              = ["${local.sub_prefix}environment:lab"]
        job_workflow_ref = ["${local.workflows}/terraform-apply.yml@refs/heads/main"]
        ref              = ["refs/heads/main"]
      }
    }
  }

  role_descriptions = {
    "rl-ci-plan"  = "GitHub Actions (project45b): plan infra/lab, read the lab, state lock, upload plan files."
    "rl-ci-apply" = "GitHub Actions (project45b) in environment lab: apply infra/lab after the owner's approval."
  }
}

resource "aws_iam_role" "ci" {
  for_each = local.trust

  name                 = each.key
  path                 = "/rl/ci/"
  description          = local.role_descriptions[each.key]
  max_session_duration = 3600

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      for sid, claims in each.value : {
        Sid       = sid
        Effect    = "Allow"
        Principal = { Federated = data.aws_iam_openid_connect_provider.github.arn }
        Action    = "sts:AssumeRoleWithWebIdentity"
        Condition = {
          StringEquals = merge(
            { "${local.oidc_host}:aud" = "sts.amazonaws.com" },
            { for claim, values in claims : "${local.oidc_host}:${claim}" => values },
          )
        }
      }
    ]
  })
}
