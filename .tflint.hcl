# tflint for every Terraform root: `tflint --chdir=<root> --config=$PWD/.tflint.hcl`.

config {
  call_module_type = "local"
}

# Terraform language: unused declarations, missing types and descriptions, provider versions.
plugin "terraform" {
  enabled = true
  preset  = "recommended"
}

# AWS: invalid argument values, deprecated types, IAM policy document checks.
plugin "aws" {
  enabled = true
  version = "0.50.0"
  source  = "github.com/terraform-linters/tflint-ruleset-aws"
}
