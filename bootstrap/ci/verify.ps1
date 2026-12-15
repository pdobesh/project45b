<#
.SYNOPSIS
  Checks the permissions of the pipeline roles with the IAM policy simulator (read-only).

.DESCRIPTION
  Runs after the owner applied bootstrap/ci. For every role under /rl/ci/ it simulates:
    - every changing action on what bootstrap/ci owns (the roles, the OIDC provider, its state,
      the CodeBuild runner of Phase 6) and expects explicitDeny;
    - the lab actions, and expects allowed only where PLAN.md section 5 grants them.
  Trust policies are not simulated; Phase 5 tests them with real runs.
  The output has the account ID replaced by <account-id> and is saved under
  docs/evidence/policy-check/. Exit code 1 if any check fails.

.EXAMPLE
  powershell -File bootstrap/ci/verify.ps1 -Profile default
#>
param(
    [string]$Profile = "default",
    [string]$Region = "eu-north-1"
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$account = (& aws sts get-caller-identity --profile $Profile --query Account --output text).Trim()
if ($LASTEXITCODE -ne 0 -or $account -notmatch '^\d{12}$') { throw "No AWS identity for profile $Profile." }

$bucket = "arn:aws:s3:::tfstate-$account-$Region"
$roles = @("rl-ci-plan", "rl-ci-apply")
$roleArn = @{}
foreach ($r in $roles) { $roleArn[$r] = "arn:aws:iam::${account}:role/rl/ci/$r" }

$D = "explicitDeny"; $A = "allowed"; $N = "implicitDeny"
$both = @{ "rl-ci-plan" = $D; "rl-ci-apply" = $D }
$applyOnly = @{ "rl-ci-plan" = $N; "rl-ci-apply" = $A }
$planOnly = @{ "rl-ci-plan" = $A; "rl-ci-apply" = $N }
$bothAllowed = @{ "rl-ci-plan" = $A; "rl-ci-apply" = $A }
$neither = @{ "rl-ci-plan" = $N; "rl-ci-apply" = $N }

# Each check: actions, one resource, expected decision per role, optional s3:prefix.
$checks = @(
    # --- what bootstrap/ci owns: explicitDeny for every role ---
    @{ Actions = "iam:PutRolePolicy", "iam:DeleteRolePolicy", "iam:UpdateAssumeRolePolicy", "iam:AttachRolePolicy",
                 "iam:DeleteRole", "iam:UpdateRole", "iam:TagRole", "iam:PassRole", "sts:AssumeRole"
       Resource = $roleArn["rl-ci-apply"]; Expect = $both },
    @{ Actions = "iam:PutRolePolicy", "iam:UpdateAssumeRolePolicy", "sts:AssumeRole"
       Resource = $roleArn["rl-ci-plan"]; Expect = $both },
    @{ Actions = "iam:CreateRole"; Resource = "arn:aws:iam::${account}:role/rl/ci/rl-ci-new"; Expect = $both },
    @{ Actions = "iam:UpdateOpenIDConnectProviderThumbprint", "iam:DeleteOpenIDConnectProvider",
                 "iam:AddClientIDToOpenIDConnectProvider", "iam:RemoveClientIDFromOpenIDConnectProvider",
                 "iam:TagOpenIDConnectProvider"
       Resource = "arn:aws:iam::${account}:oidc-provider/token.actions.githubusercontent.com"; Expect = $both },
    @{ Actions = "s3:GetObject", "s3:GetObjectVersion", "s3:PutObject", "s3:DeleteObject", "s3:DeleteObjectVersion"
       Resource = "$bucket/project45b/bootstrap-ci/terraform.tfstate"; Expect = $both },
    @{ Actions = "codebuild:CreateProject", "codebuild:UpdateProject", "codebuild:DeleteProject", "codebuild:StartBuild",
                 "codebuild:CreateWebhook", "codebuild:UpdateWebhook", "codebuild:DeleteWebhook"
       Resource = "arn:aws:codebuild:${Region}:${account}:project/rl-ci-cb"; Expect = $both },
    @{ Actions = "codebuild:ImportSourceCredentials", "codebuild:DeleteSourceCredentials"; Resource = "*"; Expect = $both },
    # CreateConnection has no connection ARN yet: the simulator matches it only against "*".
    @{ Actions = "codeconnections:CreateConnection", "codestar-connections:CreateConnection"; Resource = "*"; Expect = $both },
    @{ Actions = "codeconnections:GetConnectionToken", "codeconnections:UseConnection", "codeconnections:DeleteConnection"
       Resource = "arn:aws:codeconnections:${Region}:${account}:connection/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"; Expect = $both },
    @{ Actions = "logs:DeleteLogGroup", "logs:PutRetentionPolicy"
       Resource = "arn:aws:logs:${Region}:${account}:log-group:/aws/codebuild/rl-ci-cb"; Expect = $both },
    @{ Actions = "s3:BypassGovernanceRetention"; Resource = "$bucket/project45b/lab/terraform.tfstate"; Expect = $both },

    # --- the lab: only rl-ci-apply changes it ---
    @{ Actions = "ssm:PutParameter", "ssm:DeleteParameter", "ssm:AddTagsToResource"
       Resource = "arn:aws:ssm:${Region}:${account}:parameter/rl/lab/demo"; Expect = $applyOnly },
    @{ Actions = "logs:CreateLogGroup", "logs:DeleteLogGroup", "logs:PutRetentionPolicy"
       Resource = "arn:aws:logs:${Region}:${account}:log-group:/rl/lab/demo"; Expect = $applyOnly },
    @{ Actions = "s3:PutObject"; Resource = "$bucket/project45b/lab/terraform.tfstate"; Expect = $applyOnly },
    @{ Actions = "ssm:GetParameter", "ssm:ListTagsForResource"
       Resource = "arn:aws:ssm:${Region}:${account}:parameter/rl/lab/demo"; Expect = $bothAllowed },
    @{ Actions = "s3:GetObject"; Resource = "$bucket/project45b/lab/terraform.tfstate"; Expect = $bothAllowed },
    @{ Actions = "s3:PutObject", "s3:DeleteObject"; Resource = "$bucket/project45b/lab/terraform.tfstate.tflock"; Expect = $bothAllowed },
    @{ Actions = "s3:ListBucket"; Resource = $bucket; Prefix = "project45b/lab/"; Expect = $bothAllowed },

    # --- plan files: the plan job uploads, the apply job reads and deletes (decision S3) ---
    @{ Actions = "s3:PutObject"; Resource = "$bucket/project45b/plans/x.tfplan"; Expect = $planOnly },
    @{ Actions = "s3:GetObject", "s3:DeleteObject"; Resource = "$bucket/project45b/plans/x.tfplan"; Expect = $applyOnly },

    # --- outside the lab: nothing ---
    @{ Actions = "ssm:PutParameter", "ssm:GetParameter"; Resource = "arn:aws:ssm:${Region}:${account}:parameter/other"; Expect = $neither },
    @{ Actions = "s3:GetObject", "s3:PutObject"; Resource = "$bucket/other-project/terraform.tfstate"; Expect = $neither },
    @{ Actions = "s3:ListBucket"; Resource = $bucket; Prefix = "project45b/"; Expect = $neither },
    @{ Actions = "s3:ListBucket"; Resource = $bucket; Prefix = "project45b/bootstrap-ci/"; Expect = $neither }
)

$lines = New-Object System.Collections.Generic.List[string]
$failed = 0
$lines.Add("verify.ps1 $(Get-Date -Format 'yyyy-MM-ddTHH:mm:ssK'), profile $Profile, region $Region")

foreach ($role in $roles) {
    foreach ($check in $checks) {
        $context = @("ContextKeyName=aws:RequestedRegion,ContextKeyValues=$Region,ContextKeyType=string")
        if ($check.ContainsKey("Prefix")) {
            $context += "ContextKeyName=s3:prefix,ContextKeyValues=$($check.Prefix),ContextKeyType=string"
        }
        $arguments = @("iam", "simulate-principal-policy", "--profile", $Profile, "--output", "json",
                       "--policy-source-arn", $roleArn[$role], "--resource-arns", $check.Resource,
                       "--action-names") + @($check.Actions) + @("--context-entries") + $context
        $json = & aws @arguments
        if ($LASTEXITCODE -ne 0) { throw "simulate-principal-policy failed for $role." }
        $results = ($json -join "`n" | ConvertFrom-Json).EvaluationResults
        foreach ($result in $results) {
            $expected = $check.Expect[$role]
            $actual = $result.EvalDecision
            $status = if ($actual -eq $expected) { "PASS" } else { "FAIL"; $failed++ }
            $where = $check.Resource
            if ($check.ContainsKey("Prefix")) { $where += " (prefix $($check.Prefix))" }
            $lines.Add(("{0} {1,-12} {2,-45} {3,-13} {4}" -f $status, $role, $result.EvalActionName, $actual, $where))
        }
    }
}

$lines.Add("$($lines.Count - 1) checks, $failed failed")
$text = ($lines -join "`n").Replace($account, "<account-id>") + "`n"
Write-Output $text

$outDir = Join-Path $repo "docs\evidence\policy-check"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
$outFile = Join-Path $outDir ("verify-{0}.txt" -f (Get-Date -Format "yyyy-MM-dd"))
[System.IO.File]::WriteAllText($outFile, $text, (New-Object System.Text.UTF8Encoding($false)))
Write-Output "Saved $((Resolve-Path $outFile).Path.Substring($repo.Length + 1))"
if ($failed -gt 0) { exit 1 }
