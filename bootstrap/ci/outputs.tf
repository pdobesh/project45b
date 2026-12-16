# No ARNs: they hold the account ID, and the workflows build them from the secret ACCOUNT_ID.

output "roles" {
  description = "Pipeline roles: path/name, as the workflows reference them."
  value       = { for name, role in aws_iam_role.ci : name => "${role.path}${role.name}" }
}

output "trusted_claims" {
  description = "Per role and trust statement: the claims it requires besides aud = sts.amazonaws.com."
  value       = local.trust
}

output "codebuild_experiment" {
  description = "Phase 6: what of the CodeBuild runner experiment exists, and the status of the GitHub connection (AVAILABLE after the console handshake)."
  value = local.cb_role ? {
    mode              = var.codebuild_experiment
    role              = "/rl/ci/${local.cb_name}"
    log_group         = local.cb_log_group
    project           = local.cb_project ? local.cb_name : null
    connection        = local.cb_connection ? aws_codeconnections_connection.github[0].name : null
    connection_status = local.cb_connection ? aws_codeconnections_connection.github[0].connection_status : null
  } : null
}
