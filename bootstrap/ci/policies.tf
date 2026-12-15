# Permissions of the pipeline roles (PLAN.md section 5), as inline policies built with jsonencode,
# so that tests/ can read them in plan mode without AWS credentials.
#
# Allows are scoped to infra/lab: SSM parameters under /rl/lab/, log groups under /rl/lab/, and the
# lab keys in the shared state bucket. Every Allow carries aws:RequestedRegion. Broad statements,
# each on purpose:
#   - ssm:DescribeParameters on "*": it has no resource-level permissions. The provider calls it to
#     read a parameter's metadata. It returns metadata only, never values.
#   - logs:DescribeLogGroups on log-group:* of this region: it does not filter by group name.
#     It returns names and settings, never log events.
#
# The Deny statements ("guardrails") are attached to every role. An explicit Deny wins over any
# Allow, including one added here by mistake later. They protect what bootstrap/ci owns: the
# roles under /rl/ci/, the OIDC provider, this root's state, and the CodeBuild runner of Phase 6.

locals {
  in_region = { StringEquals = { "aws:RequestedRegion" = var.region } }

  state_bucket     = "tfstate-${local.account_id}-${var.region}"
  state_bucket_arn = "arn:aws:s3:::${local.state_bucket}"
  lab_state_key    = "${var.state_key_prefix}/lab/terraform.tfstate"
  plans_prefix     = "${var.state_key_prefix}/plans/"
  bootstrap_prefix = "${var.state_key_prefix}/bootstrap-ci/"

  lab_parameters = "arn:aws:ssm:${var.region}:${local.account_id}:parameter/rl/lab/*"
  lab_log_groups = "arn:aws:logs:${var.region}:${local.account_id}:log-group:/rl/lab/*"

  pipeline_roles = "arn:aws:iam::${local.account_id}:role/rl/ci/*"
  runner_project = "arn:aws:codebuild:*:${local.account_id}:project/rl-ci-*"
  runner_logs    = "arn:aws:logs:*:${local.account_id}:log-group:/aws/codebuild/rl-ci-*"

  # --- state: list the lab prefix, read the lab state, use its lock file (both roles) ------------

  state_lock_statements = [
    {
      # The S3 backend lists keys during init; PLAN.md question U8 checks which prefix it uses.
      Sid      = "StateListLabPrefix"
      Effect   = "Allow"
      Action   = "s3:ListBucket"
      Resource = local.state_bucket_arn
      Condition = merge(local.in_region, {
        StringLike = { "s3:prefix" = ["${var.state_key_prefix}/lab/*"] }
      })
    },
    {
      Sid       = "StateReadLab"
      Effect    = "Allow"
      Action    = "s3:GetObject"
      Resource  = "${local.state_bucket_arn}/${local.lab_state_key}"
      Condition = local.in_region
    },
    {
      # use_lockfile creates and removes <key>.tflock next to the state.
      Sid       = "StateLockFileLab"
      Effect    = "Allow"
      Action    = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
      Resource  = "${local.state_bucket_arn}/${local.lab_state_key}.tflock"
      Condition = local.in_region
    },
  ]

  # --- plan files: the plan job uploads, the apply job downloads and deletes (decision S3) -------

  plan_upload_statements = [
    {
      Sid       = "PlanFilesUpload"
      Effect    = "Allow"
      Action    = "s3:PutObject"
      Resource  = "${local.state_bucket_arn}/${local.plans_prefix}*"
      Condition = local.in_region
    },
  ]

  plan_download_statements = [
    {
      Sid       = "PlanFilesDownloadAndDelete"
      Effect    = "Allow"
      Action    = ["s3:GetObject", "s3:DeleteObject"]
      Resource  = "${local.state_bucket_arn}/${local.plans_prefix}*"
      Condition = local.in_region
    },
  ]

  # --- read the lab (both roles; refresh needs it) ------------------------------------------------

  read_statements = [
    {
      Sid       = "SsmReadLabParameters"
      Effect    = "Allow"
      Action    = ["ssm:GetParameter", "ssm:GetParameters", "ssm:ListTagsForResource"]
      Resource  = local.lab_parameters
      Condition = local.in_region
    },
    {
      Sid       = "SsmDescribeParameters"
      Effect    = "Allow"
      Action    = "ssm:DescribeParameters"
      Resource  = "*"
      Condition = local.in_region
    },
    {
      Sid       = "LogsDescribeGroups"
      Effect    = "Allow"
      Action    = "logs:DescribeLogGroups"
      Resource  = "arn:aws:logs:${var.region}:${local.account_id}:log-group:*"
      Condition = local.in_region
    },
    {
      Sid       = "LogsReadLabTags"
      Effect    = "Allow"
      Action    = ["logs:ListTagsForResource", "logs:ListTagsLogGroup"]
      Resource  = local.lab_log_groups
      Condition = local.in_region
    },
  ]

  # --- rl-ci-apply: write the lab state and change the lab ----------------------------------------

  apply_statements = [
    {
      Sid       = "StateWriteLab"
      Effect    = "Allow"
      Action    = "s3:PutObject"
      Resource  = "${local.state_bucket_arn}/${local.lab_state_key}"
      Condition = local.in_region
    },
    {
      Sid       = "SsmManageLabParameters"
      Effect    = "Allow"
      Action    = ["ssm:PutParameter", "ssm:DeleteParameter", "ssm:AddTagsToResource", "ssm:RemoveTagsFromResource"]
      Resource  = local.lab_parameters
      Condition = local.in_region
    },
    {
      Sid    = "LogsManageLabGroups"
      Effect = "Allow"
      Action = [
        "logs:CreateLogGroup",
        "logs:DeleteLogGroup",
        "logs:PutRetentionPolicy",
        "logs:DeleteRetentionPolicy",
        "logs:TagResource",
        "logs:UntagResource",
        "logs:TagLogGroup",
        "logs:UntagLogGroup",
      ]
      Resource  = local.lab_log_groups
      Condition = local.in_region
    },
  ]

  # --- guardrails: explicit Deny on what bootstrap/ci owns (every role) ---------------------------

  guardrail_statements = [
    {
      # Covers the roles, their inline policies, PassRole and AssumeRole into another pipeline role,
      # and CreateRole under /rl/ci/. NotAction also denies non-IAM actions on these ARNs.
      Sid       = "DenyChangesToPipelineRolesAndOidcProvider"
      Effect    = "Deny"
      NotAction = ["iam:Get*", "iam:List*"]
      Resource  = [local.pipeline_roles, data.aws_iam_openid_connect_provider.github.arn]
    },
    {
      Sid       = "DenyChangesToRunnerProjects"
      Effect    = "Deny"
      NotAction = ["codebuild:BatchGet*", "codebuild:List*"]
      Resource  = local.runner_project
    },
    {
      # The token fallback of Phase 6 lives in CodeBuild's source credentials.
      Sid      = "DenyCodeBuildSourceCredentials"
      Effect   = "Deny"
      Action   = ["codebuild:ImportSourceCredentials", "codebuild:DeleteSourceCredentials", "codebuild:PersistOAuthToken"]
      Resource = "*"
    },
    {
      # The GitHub link of Phase 6. Neither role needs it at all.
      Sid      = "DenyConnections"
      Effect   = "Deny"
      Action   = ["codeconnections:*", "codestar-connections:*"]
      Resource = "*"
    },
    {
      Sid      = "DenyRunnerLogDeletion"
      Effect   = "Deny"
      Action   = ["logs:DeleteLogGroup", "logs:DeleteLogStream", "logs:PutRetentionPolicy", "logs:DeleteRetentionPolicy"]
      Resource = local.runner_logs
    },
    {
      Sid      = "DenyBootstrapState"
      Effect   = "Deny"
      Action   = "s3:*"
      Resource = "${local.state_bucket_arn}/${local.bootstrap_prefix}*"
    },
    # No Deny on listing that prefix: a Deny with s3:prefix is bypassed by a shorter prefix
    # (Access Analyzer S3_PREFIX_IN_NEGATIVE_CONTEXT). Listing is allowed only under the lab prefix.
    {
      Sid      = "DenyGovernanceBypass"
      Effect   = "Deny"
      Action   = "s3:BypassGovernanceRetention"
      Resource = "*"
    },
  ]

  # --- role/policy name => statements -------------------------------------------------------------
  # IAM limit: all inline policies of one role together at most 10,240 characters (tests/ checks it).

  role_policy_statements = {
    "rl-ci-plan/state"       = concat(local.state_lock_statements, local.plan_upload_statements)
    "rl-ci-plan/read"        = local.read_statements
    "rl-ci-plan/guardrails"  = local.guardrail_statements
    "rl-ci-apply/state"      = concat(local.state_lock_statements, local.plan_download_statements)
    "rl-ci-apply/read"       = local.read_statements
    "rl-ci-apply/manage"     = local.apply_statements
    "rl-ci-apply/guardrails" = local.guardrail_statements
  }

  role_policy_documents = {
    for key, statements in local.role_policy_statements :
    key => jsonencode({ Version = "2012-10-17", Statement = statements })
  }
}

resource "aws_iam_role_policy" "ci" {
  for_each = local.role_policy_documents

  role   = aws_iam_role.ci[split("/", each.key)[0]].name
  name   = split("/", each.key)[1]
  policy = each.value
}
