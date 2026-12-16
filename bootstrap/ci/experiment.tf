# The CodeBuild runner experiment of PLAN.md Phase 6 (decisions L1, W1, R1). Everything here exists
# only while var.codebuild_experiment is not "off":
#
#   off        nothing (the default, and the state after the teardown);
#   pending    the GitHub connection (status PENDING until the owner's console handshake), the role
#              rl-ci-cb and its log group;
#   connection the same, plus the runner project and its webhook. A webhook cannot be created while
#              the connection is PENDING, hence two plain applies instead of -target;
#   pat        token fallback if CreateConnection is refused (PLAN.md U7): role, log group, project and
#              webhook, no connection. The token is imported by the owner with
#              import-source-credentials, never through Terraform.
#
# The runner role rl-ci-cb can read the lab and use the lab state lock, nothing more: a job that
# reaches the runner through a failed filter gets no write access (R1). Its build log group and, with
# a connection, the connection are its only other resources.

locals {
  cb_role       = var.codebuild_experiment != "off"
  cb_connection = contains(["pending", "connection"], var.codebuild_experiment)
  cb_project    = contains(["connection", "pat"], var.codebuild_experiment)

  cb_name          = "rl-ci-cb"
  cb_project_arn   = "arn:aws:codebuild:${var.region}:${local.account_id}:project/${local.cb_name}"
  cb_log_group     = "/aws/codebuild/${local.cb_name}"
  cb_log_group_arn = "arn:aws:logs:${var.region}:${local.account_id}:log-group:${local.cb_log_group}"

  # The workflow that may use the runner, and the only GitHub account whose events start a build.
  cb_workflow_name = "codebuild-experiment"

  # CodeConnections was renamed from CodeStar Connections; IAM knows both prefixes.
  cb_connection_prefixes = ["codeconnections", "codestar-connections"]
  cb_connection_reads    = ["GetConnection", "GetConnectionToken"]
  cb_connection_denied = [
    "Create*", "Delete*", "Update*", "Tag*", "Untag*", "Use*", "Pass*", "Start*", "Register*",
    "GetIndividualAccessToken", "GetInstallationUrl",
  ]

  cb_runner_statements = concat(
    [
      {
        Sid       = "OwnBuildLogs"
        Effect    = "Allow"
        Action    = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource  = [local.cb_log_group_arn, "${local.cb_log_group_arn}:log-stream:*"]
        Condition = local.in_region
      },
    ],
    [
      for connection in aws_codeconnections_connection.github : {
        # The two actions the CodeBuild documentation lists for a GitHub App connection, under both
        # service prefixes. CodeBuild checks the old one: on 2026-12-16 CreateProject failed because
        # the role was denied codestar-connections:GetConnection on this codeconnections ARN
        # (CloudTrail). GetConnectionToken is permission-only: no API returns the token to a step.
        Sid       = "OwnConnection"
        Effect    = "Allow"
        Action    = flatten([for prefix in local.cb_connection_prefixes : [for a in local.cb_connection_reads : "${prefix}:${a}"]])
        Resource  = connection.arn
        Condition = local.in_region
      }
    ],
  )

  # The guardrails of the OIDC roles, with one difference: instead of every connection action,
  # rl-ci-cb is denied every connection action except the two reads above, under both prefixes.
  cb_guardrail_statements = concat(
    [for s in local.guardrail_statements : s if s.Sid != "DenyConnections"],
    [
      {
        Sid      = "DenyConnectionsExceptOwnUse"
        Effect   = "Deny"
        Action   = flatten([for prefix in local.cb_connection_prefixes : [for a in local.cb_connection_denied : "${prefix}:${a}"]])
        Resource = "*"
      },
    ],
  )

  # Encoded first: the statement lists have different types, the documents are all strings.
  cb_policy_documents = {
    for key, statements in {
      "rl-ci-cb/state"      = local.state_lock_statements
      "rl-ci-cb/read"       = local.read_statements
      "rl-ci-cb/runner"     = local.cb_runner_statements
      "rl-ci-cb/guardrails" = local.cb_guardrail_statements
    } : key => jsonencode({ Version = "2012-10-17", Statement = statements }) if local.cb_role
  }
}

resource "aws_codeconnections_connection" "github" {
  count = local.cb_connection ? 1 : 0

  name          = "${local.cb_name}-github"
  provider_type = "GitHub"
}

resource "aws_iam_role" "cb" {
  count = local.cb_role ? 1 : 0

  name                 = local.cb_name
  path                 = "/rl/ci/"
  description          = "CodeBuild runner rl-ci-cb (project45b, PLAN.md Phase 6): read the lab and use the state lock."
  max_session_duration = 3600

  # The shape probe 3 tested on 2026-12-16: CodeBuild, for this project of this account only.
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "CodeBuildForThisProjectOnly"
        Effect    = "Allow"
        Principal = { Service = "codebuild.amazonaws.com" }
        Action    = "sts:AssumeRole"
        Condition = {
          ArnEquals    = { "aws:SourceArn" = local.cb_project_arn }
          StringEquals = { "aws:SourceAccount" = local.account_id }
        }
      },
    ]
  })
}

resource "aws_iam_role_policy" "cb" {
  for_each = local.cb_policy_documents

  role   = aws_iam_role.cb[0].name
  name   = split("/", each.key)[1]
  policy = each.value
}

# No customer-managed KMS key: CloudWatch Logs encrypts with an AWS-owned key already, the group
# lives for the experiment only, and a CMK would cost about 1 USD a month and need KMS permissions.
#trivy:ignore:AVD-AWS-0017
resource "aws_cloudwatch_log_group" "cb" {
  count = local.cb_role ? 1 : 0

  name              = local.cb_log_group
  retention_in_days = 7
}

resource "aws_codebuild_project" "cb" {
  count = local.cb_project ? 1 : 0

  name                   = local.cb_name
  description            = "project45b Phase 6: GitHub Actions runner for workflow ${local.cb_workflow_name}. Experiment only."
  service_role           = aws_iam_role.cb[0].arn
  build_timeout          = 20
  queued_timeout         = 5
  concurrent_build_limit = 1

  source {
    type            = "GITHUB"
    location        = "https://github.com/${var.github_owner}/${var.github_repo}.git"
    git_clone_depth = 1
    # Ignored: a runner job runs its workflow steps, not this buildspec, unless its label carries
    # buildspec-override:true, which tools/check_workflows.py refuses.
    buildspec = "version: 0.2\nphases:\n  build:\n    commands:\n      - echo \"rl-ci-cb runs GitHub Actions jobs only\"\n"

    dynamic "auth" {
      for_each = aws_codeconnections_connection.github
      content {
        type     = "CODECONNECTIONS"
        resource = auth.value.arn
      }
    }
  }

  environment {
    type                        = "ARM_CONTAINER"
    compute_type                = "BUILD_GENERAL1_SMALL"
    image                       = "aws/codebuild/amazonlinux-aarch64-standard:3.0"
    image_pull_credentials_type = "CODEBUILD"
    privileged_mode             = false
  }

  artifacts {
    type = "NO_ARTIFACTS"
  }

  logs_config {
    cloudwatch_logs {
      status     = "ENABLED"
      group_name = aws_cloudwatch_log_group.cb[0].name
    }
    s3_logs {
      status = "DISABLED"
    }
  }

  # IAM is eventually consistent: CodeBuild validates the role when the project is created.
  depends_on = [aws_iam_role_policy.cb]
}

# One filter group, all patterns anchored (W1): a queued job of the workflow codebuild-experiment,
# started by the owner's account. PLAN.md U1 tests whether ACTOR_ACCOUNT_ID applies to this event.
resource "aws_codebuild_webhook" "cb" {
  count = local.cb_project ? 1 : 0

  project_name = aws_codebuild_project.cb[0].name
  build_type   = "BUILD"

  filter_group {
    filter {
      type                    = "EVENT"
      pattern                 = "WORKFLOW_JOB_QUEUED"
      exclude_matched_pattern = false
    }
    filter {
      type                    = "ACTOR_ACCOUNT_ID"
      pattern                 = "^${var.github_owner_id}$"
      exclude_matched_pattern = false
    }
    filter {
      type                    = "WORKFLOW_NAME"
      pattern                 = "^${local.cb_workflow_name}$"
      exclude_matched_pattern = false
    }
  }
}
