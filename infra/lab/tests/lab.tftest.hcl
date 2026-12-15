# Plan-mode tests with a mocked provider: no AWS credentials, nothing is created.
# They check that everything stays where the pipeline roles of bootstrap/ci may act: /rl/lab/.

mock_provider "aws" {}

run "resources_stay_under_rl_lab" {
  command = plan

  assert {
    condition     = length(aws_ssm_parameter.demo) == 3
    error_message = "infra/lab has exactly three demo parameters (PLAN.md decision A2)."
  }

  assert {
    condition     = alltrue([for p in aws_ssm_parameter.demo : startswith(p.name, "/rl/lab/")])
    error_message = "Every parameter must live under /rl/lab/: the pipeline roles may change nothing else."
  }

  assert {
    condition     = startswith(aws_cloudwatch_log_group.demo.name, "/rl/lab/")
    error_message = "The log group must live under /rl/lab/: the pipeline roles may change nothing else."
  }
}

run "parameters_are_free_and_not_secret" {
  command = plan

  assert {
    condition     = alltrue([for p in aws_ssm_parameter.demo : p.type == "String" && p.tier == "Standard"])
    error_message = "Standard String parameters only: no charge, no KMS key, nothing the roles cannot read."
  }

  assert {
    condition     = aws_cloudwatch_log_group.demo.retention_in_days == 7
    error_message = "The demo log group keeps its events for 7 days."
  }
}

run "region_is_fixed" {
  command = plan

  variables {
    region = "eu-west-1"
  }

  expect_failures = [var.region]
}
