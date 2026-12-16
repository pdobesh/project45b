# Plan-mode tests of the CodeBuild runner experiment (experiment.tf, PLAN.md Phase 6), with a mocked
# provider: no AWS credentials, nothing is created. The ARNs Terraform computes are fixed here so that
# the policies can be read during plan.

mock_provider "aws" {
  override_data {
    target = data.aws_caller_identity.current
    values = {
      account_id = "123456789012"
    }
  }

  override_data {
    target = data.aws_iam_openid_connect_provider.github
    values = {
      arn            = "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com"
      client_id_list = ["sts.amazonaws.com"]
    }
  }

  override_resource {
    target          = aws_codeconnections_connection.github
    override_during = plan
    values = {
      arn               = "arn:aws:codeconnections:eu-north-1:123456789012:connection/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
      connection_status = "PENDING"
    }
  }

  override_resource {
    target          = aws_iam_role.cb
    override_during = plan
    values = {
      arn = "arn:aws:iam::123456789012:role/rl/ci/rl-ci-cb"
    }
  }
}

run "off_creates_nothing" {
  command = plan

  assert {
    condition = (
      length(aws_codeconnections_connection.github) + length(aws_iam_role.cb) + length(aws_iam_role_policy.cb)
      + length(aws_cloudwatch_log_group.cb) + length(aws_codebuild_project.cb) + length(aws_codebuild_webhook.cb)
    ) == 0
    error_message = "With codebuild_experiment = off (the default), nothing of the experiment exists."
  }

  assert {
    condition     = output.codebuild_experiment == null
    error_message = "The experiment output is null when it is off."
  }
}

run "pending_creates_connection_role_and_log_group_only" {
  command = plan

  variables {
    codebuild_experiment = "pending"
  }

  assert {
    condition = (
      length(aws_codeconnections_connection.github) == 1 && length(aws_iam_role.cb) == 1
      && length(aws_cloudwatch_log_group.cb) == 1
      && length(aws_codebuild_project.cb) == 0 && length(aws_codebuild_webhook.cb) == 0
    )
    error_message = "pending creates the connection, the role and the log group, but no project or webhook (the connection is PENDING)."
  }

  assert {
    condition = (
      aws_codeconnections_connection.github[0].provider_type == "GitHub"
      && aws_cloudwatch_log_group.cb[0].name == "/aws/codebuild/rl-ci-cb"
      && aws_cloudwatch_log_group.cb[0].retention_in_days == 7
    )
    error_message = "A GitHub connection, and the log group /aws/codebuild/rl-ci-cb with 7 days retention."
  }
}

run "connection_adds_the_runner_project" {
  command = plan

  variables {
    codebuild_experiment = "connection"
  }

  assert {
    condition = (
      aws_codebuild_project.cb[0].name == "rl-ci-cb"
      && aws_codebuild_project.cb[0].service_role == "arn:aws:iam::123456789012:role/rl/ci/rl-ci-cb"
      && aws_codebuild_project.cb[0].build_timeout == 20
      && aws_codebuild_project.cb[0].queued_timeout == 5
      && aws_codebuild_project.cb[0].concurrent_build_limit == 1
      && length(aws_codebuild_project.cb[0].vpc_config) == 0
      && aws_codebuild_project.cb[0].artifacts[0].type == "NO_ARTIFACTS"
    )
    error_message = "The runner project: its own role, 20 min build, 5 min queue, one build at a time, no VPC, no artifacts (R1)."
  }

  assert {
    condition = (
      aws_codebuild_project.cb[0].environment[0].type == "ARM_CONTAINER"
      && aws_codebuild_project.cb[0].environment[0].compute_type == "BUILD_GENERAL1_SMALL"
      && aws_codebuild_project.cb[0].environment[0].image == "aws/codebuild/amazonlinux-aarch64-standard:3.0"
      && aws_codebuild_project.cb[0].environment[0].privileged_mode == false
    )
    error_message = "ARM small with the managed Amazon Linux image, privileged mode off (R1)."
  }

  assert {
    condition = (
      aws_codebuild_project.cb[0].source[0].type == "GITHUB"
      && aws_codebuild_project.cb[0].source[0].location == "https://github.com/pdobesh/project45b.git"
      && length(aws_codebuild_project.cb[0].source[0].auth) == 1
      && aws_codebuild_project.cb[0].source[0].auth[0].type == "CODECONNECTIONS"
      && aws_codebuild_project.cb[0].source[0].auth[0].resource == "arn:aws:codeconnections:eu-north-1:123456789012:connection/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    )
    error_message = "The source is this repository, authenticated through the project's own connection (L1)."
  }

  assert {
    condition = (
      aws_codebuild_project.cb[0].logs_config[0].cloudwatch_logs[0].status == "ENABLED"
      && aws_codebuild_project.cb[0].logs_config[0].cloudwatch_logs[0].group_name == "/aws/codebuild/rl-ci-cb"
      && aws_codebuild_project.cb[0].logs_config[0].s3_logs[0].status == "DISABLED"
    )
    error_message = "Build logs go to the project's own log group only."
  }

  assert {
    condition = (
      aws_codebuild_webhook.cb[0].build_type == "BUILD"
      && [
        for group in aws_codebuild_webhook.cb[0].filter_group : [
          for f in group.filter : { type = f.type, pattern = f.pattern, exclude = f.exclude_matched_pattern }
        ]
      ]
      == [[
        { type = "EVENT", pattern = "WORKFLOW_JOB_QUEUED", exclude = false },
        { type = "ACTOR_ACCOUNT_ID", pattern = "^354404008$", exclude = false },
        { type = "WORKFLOW_NAME", pattern = "^codebuild-experiment$", exclude = false },
      ]]
    )
    error_message = "One filter group: queued jobs of workflow codebuild-experiment by the owner's account, all patterns anchored (W1)."
  }

  assert {
    condition = (
      jsondecode(aws_iam_role.cb[0].assume_role_policy).Statement == [{
        Sid       = "CodeBuildForThisProjectOnly"
        Effect    = "Allow"
        Principal = { Service = "codebuild.amazonaws.com" }
        Action    = "sts:AssumeRole"
        Condition = {
          ArnEquals    = { "aws:SourceArn" = "arn:aws:codebuild:eu-north-1:123456789012:project/rl-ci-cb" }
          StringEquals = { "aws:SourceAccount" = "123456789012" }
        }
      }]
    )
    error_message = "rl-ci-cb trusts CodeBuild for its own project in this account only."
  }

  assert {
    condition     = aws_iam_role.cb[0].path == "/rl/ci/" && aws_iam_role.cb[0].max_session_duration == 3600
    error_message = "rl-ci-cb lives under /rl/ci/ (and so under the guardrails) with one-hour sessions."
  }

  assert {
    condition = (
      [for s in jsondecode(aws_iam_role_policy.cb["rl-ci-cb/runner"].policy).Statement : { sid = s.Sid, action = s.Action, resource = s.Resource }]
      == [
        {
          sid    = "OwnBuildLogs"
          action = ["logs:CreateLogStream", "logs:PutLogEvents"]
          resource = [
            "arn:aws:logs:eu-north-1:123456789012:log-group:/aws/codebuild/rl-ci-cb",
            "arn:aws:logs:eu-north-1:123456789012:log-group:/aws/codebuild/rl-ci-cb:log-stream:*",
          ]
        },
        {
          sid = "OwnConnection"
          action = [
            "codeconnections:GetConnection", "codeconnections:GetConnectionToken",
            "codestar-connections:GetConnection", "codestar-connections:GetConnectionToken",
          ]
          resource = "arn:aws:codeconnections:eu-north-1:123456789012:connection/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
        },
      ]
    )
    error_message = "Besides reading the lab, rl-ci-cb writes its own build logs and uses its own connection, nothing else."
  }
}

run "runner_role_stays_read_only" {
  command = plan

  variables {
    codebuild_experiment = "connection"
  }

  assert {
    condition = alltrue(flatten([
      for key, p in aws_iam_role_policy.cb : [
        for s in jsondecode(p.policy).Statement :
        s.Effect != "Allow" || (
          can(s.Action) && can(s.Resource) && !can(s.NotAction) && !can(s.NotResource)
          && try(s.Condition.StringEquals["aws:RequestedRegion"] == "eu-north-1", false)
          && alltrue([for a in flatten([s.Action]) : !strcontains(a, "*") && !startswith(a, "iam:") && !startswith(a, "sts:")])
          && (flatten([s.Resource]) != ["*"] || flatten([s.Action]) == ["ssm:DescribeParameters"])
        )
      ]
    ]))
    error_message = "Every Allow of rl-ci-cb: named actions, no IAM or STS, limited to eu-north-1, Resource \"*\" only for ssm:DescribeParameters."
  }

  assert {
    condition = alltrue(flatten([
      for key, p in aws_iam_role_policy.cb : [
        for s in jsondecode(p.policy).Statement : [
          for a in flatten([try(s.Action, [])]) :
          s.Effect != "Allow" || !contains([
            "ssm:PutParameter", "ssm:DeleteParameter", "ssm:AddTagsToResource", "ssm:RemoveTagsFromResource",
            "logs:CreateLogGroup", "logs:DeleteLogGroup", "logs:PutRetentionPolicy", "logs:TagResource",
            "s3:PutObject", "s3:DeleteObject",
          ], a) || endswith(flatten([s.Resource])[0], ".tflock")
        ]
      ]
    ]))
    error_message = "rl-ci-cb may change nothing in the lab and may write only the state lock file."
  }

  assert {
    condition = alltrue(flatten([
      for key, p in aws_iam_role_policy.cb : [
        for s in jsondecode(p.policy).Statement : [
          for r in flatten([s.Resource]) :
          s.Effect != "Allow" || (!strcontains(r, "/plans/") && !strcontains(r, "bootstrap-ci") && !strcontains(r, "/rl/ci/"))
        ]
      ]
    ]))
    error_message = "rl-ci-cb reaches no plan file and nothing of bootstrap/ci except its own log group and connection."
  }

  assert {
    condition     = sum([for key, p in aws_iam_role_policy.cb : length(p.policy)]) <= 10240
    error_message = "The inline policies of rl-ci-cb exceed IAM's 10,240-character limit."
  }

  assert {
    condition = (
      [for s in jsondecode(aws_iam_role_policy.cb["rl-ci-cb/guardrails"].policy).Statement : s if s.Sid != "DenyConnectionsExceptOwnUse"]
      == [for s in jsondecode(aws_iam_role_policy.ci["rl-ci-plan/guardrails"].policy).Statement : s if s.Sid != "DenyConnections"]
    )
    error_message = "rl-ci-cb carries the guardrails of the OIDC roles."
  }

  assert {
    condition = anytrue([
      for s in jsondecode(aws_iam_role_policy.cb["rl-ci-cb/guardrails"].policy).Statement :
      s.Sid == "DenyConnectionsExceptOwnUse" && s.Effect == "Deny" && s.Resource == "*"
      && alltrue(flatten([
        for prefix in ["codeconnections", "codestar-connections"] : [
          for a in ["Create*", "Delete*", "Update*", "Use*", "Pass*", "GetIndividualAccessToken"] : contains(s.Action, "${prefix}:${a}")
        ]
      ]))
      && alltrue([for a in s.Action : !endswith(a, ":*") && !strcontains(a, "GetConnection")])
    ])
    error_message = "rl-ci-cb is denied every connection change under both prefixes; only GetConnection and GetConnectionToken stay open."
  }
}

run "pat_uses_no_connection" {
  command = plan

  variables {
    codebuild_experiment = "pat"
  }

  assert {
    condition = (
      length(aws_codeconnections_connection.github) == 0
      && length(aws_codebuild_project.cb) == 1 && length(aws_codebuild_webhook.cb) == 1
      && length(aws_codebuild_project.cb[0].source[0].auth) == 0
    )
    error_message = "pat: project and webhook with the imported token as account default, no connection."
  }

  assert {
    condition = (
      [for s in jsondecode(aws_iam_role_policy.cb["rl-ci-cb/runner"].policy).Statement : s.Sid] == ["OwnBuildLogs"]
    )
    error_message = "Without a connection, rl-ci-cb has no connection permission."
  }
}

run "unknown_mode_is_refused" {
  command = plan

  variables {
    codebuild_experiment = "on"
  }

  expect_failures = [var.codebuild_experiment]
}
