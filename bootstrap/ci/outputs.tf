# No ARNs: they hold the account ID, and the workflows build them from the secret ACCOUNT_ID.

output "roles" {
  description = "Pipeline roles: path/name, as the workflows reference them."
  value       = { for name, role in aws_iam_role.ci : name => "${role.path}${role.name}" }
}

output "trusted_claims" {
  description = "Per role and trust statement: the claims it requires besides aud = sts.amazonaws.com."
  value       = local.trust
}
