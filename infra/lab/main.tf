# What the pipeline plans and applies (PLAN.md decision A2): three SSM parameters and one log group,
# all under /rl/lab/. They cost nothing, apply in seconds, and every action on them has a
# resource-level ARN that the roles in bootstrap/ci are scoped to. A console edit shows up as drift.
#
# The values are not secret, so they use insecure_value: the plan comment then shows the change
# instead of "(sensitive value)". Never put a secret here: the plan comment is public.

locals {
  parameter_prefix = "/rl/lab/demo"

  parameters = {
    environment = "lab"
    message     = "Planned by terraform-plan on a pull request, applied by terraform-apply after approval in lab."
    revision    = "1"
  }
}

resource "aws_ssm_parameter" "demo" {
  for_each = local.parameters

  name           = "${local.parameter_prefix}/${each.key}"
  description    = "project45b demo parameter, managed by infra/lab"
  type           = "String"
  tier           = "Standard"
  insecure_value = each.value
}

# No customer-managed KMS key: CloudWatch Logs encrypts with an AWS-owned key already, the group stays
# empty, and a CMK would cost about 1 USD a month and need KMS permissions in both roles.
#trivy:ignore:AVD-AWS-0017
resource "aws_cloudwatch_log_group" "demo" {
  name              = local.parameter_prefix
  retention_in_days = 7
}
