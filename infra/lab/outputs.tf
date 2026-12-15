# Names only: ARNs hold the account ID, and outputs end up in public logs and comments.

output "parameters" {
  description = "Names of the demo parameters."
  value       = sort([for p in aws_ssm_parameter.demo : p.name])
}

output "log_group" {
  description = "Name of the demo log group."
  value       = aws_cloudwatch_log_group.demo.name
}
