# Plan-mode tests with a mocked provider: no AWS credentials, nothing is created.
# They read the trust and permission policies straight from the planned values.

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
}

run "trust_policies_require_exact_claims" {
  command = plan

  assert {
    condition = (
      { for s in jsondecode(aws_iam_role.ci["rl-ci-apply"].assume_role_policy).Statement : s.Sid => s.Condition.StringEquals }
      == {
        LabEnvironment = {
          "token.actions.githubusercontent.com:aud"              = "sts.amazonaws.com"
          "token.actions.githubusercontent.com:sub"              = ["repo:pdobesh@354404008/project45b@1497788619:environment:lab"]
          "token.actions.githubusercontent.com:job_workflow_ref" = ["pdobesh/project45b/.github/workflows/terraform-apply.yml@refs/heads/main"]
          "token.actions.githubusercontent.com:ref"              = ["refs/heads/main"]
        }
      }
    )
    error_message = "rl-ci-apply must trust only environment lab, in terraform-apply.yml on main."
  }

  assert {
    condition = (
      { for s in jsondecode(aws_iam_role.ci["rl-ci-plan"].assume_role_policy).Statement : s.Sid => s.Condition.StringEquals }
      == {
        PullRequest = {
          "token.actions.githubusercontent.com:aud"      = "sts.amazonaws.com"
          "token.actions.githubusercontent.com:sub"      = ["repo:pdobesh@354404008/project45b@1497788619:pull_request"]
          "token.actions.githubusercontent.com:workflow" = ["terraform-plan"]
        }
        Main = {
          "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
          "token.actions.githubusercontent.com:sub" = ["repo:pdobesh@354404008/project45b@1497788619:ref:refs/heads/main"]
          "token.actions.githubusercontent.com:job_workflow_ref" = [
            "pdobesh/project45b/.github/workflows/terraform-apply.yml@refs/heads/main",
            "pdobesh/project45b/.github/workflows/drift.yml@refs/heads/main",
          ]
        }
      }
    )
    error_message = "rl-ci-plan must trust pull requests in terraform-plan only, and main in terraform-apply.yml and drift.yml only."
  }

  assert {
    condition = alltrue(flatten([
      for policy in [aws_iam_role.ci["rl-ci-plan"].assume_role_policy, aws_iam_role.ci["rl-ci-apply"].assume_role_policy] : [
        for s in jsondecode(policy).Statement :
        s.Effect == "Allow"
        && s.Action == "sts:AssumeRoleWithWebIdentity"
        && s.Principal == { Federated = "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com" }
        && keys(s.Condition) == ["StringEquals"]
        && s.Condition.StringEquals["token.actions.githubusercontent.com:aud"] == "sts.amazonaws.com"
        && length(s.Condition.StringEquals["token.actions.githubusercontent.com:sub"]) == 1
      ]
    ]))
    error_message = "Every statement: web identity from the GitHub provider, StringEquals only, aud pinned, exactly one subject."
  }

  assert {
    condition = alltrue(flatten([
      for policy in [aws_iam_role.ci["rl-ci-plan"].assume_role_policy, aws_iam_role.ci["rl-ci-apply"].assume_role_policy] : [
        for s in jsondecode(policy).Statement : [
          for values in values(s.Condition.StringEquals) : [
            for value in flatten([values]) : !strcontains(value, "*") && !strcontains(value, "?")
          ]
        ]
      ]
    ]))
    error_message = "No trusted claim may contain a wildcard."
  }

  assert {
    condition = alltrue([
      for name in ["rl-ci-plan", "rl-ci-apply"] :
      aws_iam_role.ci[name].path == "/rl/ci/" && aws_iam_role.ci[name].max_session_duration == 3600
    ])
    error_message = "Both roles live under /rl/ci/ with one-hour sessions."
  }
}

run "permissions_stay_least_privilege" {
  command = plan

  assert {
    condition = alltrue(flatten([
      for key, p in aws_iam_role_policy.ci : [
        for s in jsondecode(p.policy).Statement :
        s.Effect != "Allow" || (
          can(s.Action) && can(s.Resource) && !can(s.NotAction) && !can(s.NotResource)
          && length(setintersection(toset(flatten([s.Action])), toset(["*", "iam:*", "sts:*", "s3:*", "ssm:*", "logs:*"]))) == 0
          && alltrue([for a in flatten([s.Action]) : !startswith(a, "iam:") && !startswith(a, "sts:")])
        )
      ]
    ]))
    error_message = "No Allow with NotAction/NotResource, service wildcards, or any IAM or STS action."
  }

  assert {
    condition = alltrue(flatten([
      for key, p in aws_iam_role_policy.ci : [
        for s in jsondecode(p.policy).Statement :
        s.Effect != "Allow" || try(s.Condition.StringEquals["aws:RequestedRegion"] == "eu-north-1", false)
      ]
    ]))
    error_message = "Every Allow is limited to eu-north-1."
  }

  assert {
    condition = alltrue(flatten([
      for key, p in aws_iam_role_policy.ci : [
        for s in jsondecode(p.policy).Statement :
        s.Effect != "Allow" || flatten([s.Resource]) != ["*"] || flatten([s.Action]) == ["ssm:DescribeParameters"]
      ]
    ]))
    error_message = "Only ssm:DescribeParameters (no resource-level permissions) may use Resource \"*\"."
  }

  assert {
    condition = alltrue(flatten([
      for key, p in aws_iam_role_policy.ci : [
        for s in jsondecode(p.policy).Statement : [
          for r in flatten([s.Resource]) :
          s.Effect != "Allow" || !strcontains(r, "bootstrap-ci") && !strcontains(r, "/rl/ci/") && !strcontains(r, "rl-ci-")
        ]
      ]
    ]))
    error_message = "No Allow may name a resource of bootstrap/ci."
  }

  assert {
    condition = alltrue([
      for role in ["rl-ci-plan", "rl-ci-apply"] :
      sum([for key, p in aws_iam_role_policy.ci : length(p.policy) if startswith(key, "${role}/")]) <= 10240
    ])
    error_message = "The inline policies of one role exceed IAM's 10,240-character limit."
  }
}

run "plan_role_cannot_change_the_lab" {
  command = plan

  assert {
    condition = alltrue(flatten([
      for key, p in aws_iam_role_policy.ci : [
        for s in jsondecode(p.policy).Statement : [
          for a in flatten([try(s.Action, [])]) :
          s.Effect != "Allow" || !contains([
            "ssm:PutParameter", "ssm:DeleteParameter", "ssm:AddTagsToResource", "ssm:RemoveTagsFromResource",
            "logs:CreateLogGroup", "logs:DeleteLogGroup", "logs:PutRetentionPolicy", "logs:TagResource",
            "s3:DeleteObject",
          ], a) || (a == "s3:DeleteObject" && endswith(flatten([s.Resource])[0], ".tflock"))
        ]
      ] if startswith(key, "rl-ci-plan/")
    ]))
    error_message = "rl-ci-plan may delete only its lock file and may not change the lab."
  }

  assert {
    condition = alltrue(flatten([
      for key, p in aws_iam_role_policy.ci : [
        for s in jsondecode(p.policy).Statement :
        s.Effect != "Allow" || !contains(flatten([s.Action]), "s3:PutObject")
        || contains([
          "arn:aws:s3:::tfstate-123456789012-eu-north-1/project45b/lab/terraform.tfstate.tflock",
          "arn:aws:s3:::tfstate-123456789012-eu-north-1/project45b/plans/*",
        ], s.Resource)
      ] if startswith(key, "rl-ci-plan/")
    ]))
    error_message = "rl-ci-plan may write only the lock file and plan files, never the state."
  }

  assert {
    condition = alltrue(flatten([
      for key, p in aws_iam_role_policy.ci : [
        for s in jsondecode(p.policy).Statement :
        s.Effect != "Allow" || !contains(flatten([s.Action]), "s3:PutObject")
        || !strcontains(s.Resource, "/plans/")
      ] if startswith(key, "rl-ci-apply/")
    ]))
    error_message = "rl-ci-apply may not write plan files: the plan job writes them, the apply job only reads (decision S3)."
  }
}

run "guardrails_protect_bootstrap_ci" {
  command = plan

  assert {
    condition = alltrue([
      for role in ["rl-ci-plan", "rl-ci-apply"] :
      aws_iam_role_policy.ci["${role}/guardrails"].policy == aws_iam_role_policy.ci["rl-ci-plan/guardrails"].policy
    ])
    error_message = "Both roles carry the same guardrails."
  }

  assert {
    condition = (
      [for s in jsondecode(aws_iam_role_policy.ci["rl-ci-plan/guardrails"].policy).Statement : s.Effect]
      == [for s in jsondecode(aws_iam_role_policy.ci["rl-ci-plan/guardrails"].policy).Statement : "Deny"]
    )
    error_message = "The guardrails policy holds Deny statements only."
  }

  assert {
    condition = anytrue([
      for s in jsondecode(aws_iam_role_policy.ci["rl-ci-plan/guardrails"].policy).Statement :
      try(s.NotAction, null) == ["iam:Get*", "iam:List*"]
      && toset(s.Resource) == toset([
        "arn:aws:iam::123456789012:role/rl/ci/*",
        "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com",
      ])
    ])
    error_message = "Every action except iam:Get*/List* is denied on the pipeline roles and the OIDC provider."
  }

  assert {
    condition = anytrue([
      for s in jsondecode(aws_iam_role_policy.ci["rl-ci-plan/guardrails"].policy).Statement :
      try(s.Action, null) == "s3:*" && s.Resource == "arn:aws:s3:::tfstate-123456789012-eu-north-1/project45b/bootstrap-ci/*"
    ])
    error_message = "Every S3 action is denied on the state of bootstrap/ci."
  }

  assert {
    condition = anytrue([
      for s in jsondecode(aws_iam_role_policy.ci["rl-ci-plan/guardrails"].policy).Statement :
      try(s.NotAction, null) == ["codebuild:BatchGet*", "codebuild:List*"]
      && s.Resource == "arn:aws:codebuild:*:123456789012:project/rl-ci-*"
    ])
    error_message = "Changes to the CodeBuild runner projects (and their webhooks) are denied."
  }

  assert {
    condition = anytrue([
      for s in jsondecode(aws_iam_role_policy.ci["rl-ci-plan/guardrails"].policy).Statement :
      try(s.Action, null) == "s3:BypassGovernanceRetention" && s.Resource == "*"
    ])
    error_message = "s3:BypassGovernanceRetention is denied everywhere."
  }
}

run "region_is_fixed" {
  command = plan

  variables {
    region = "us-east-1"
  }

  expect_failures = [var.region]
}
