<#
.SYNOPSIS
  Checks the permissions of the pipeline roles with the IAM policy simulator (read-only).

.DESCRIPTION
  Runs after the owner applied bootstrap/ci. For every role under /rl/ci/ it simulates (rl-ci-cb
  only while the CodeBuild experiment of Phase 6 exists):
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
# rl-ci-cb exists only during Phase 6. list-roles does not fail when it is absent.
# Text output, split here: PowerShell 5.1 returns a JSON array from ConvertFrom-Json as one object.
$present = ((& aws iam list-roles --profile $Profile --path-prefix /rl/ci/ --query "Roles[].RoleName" --output text) -join " ") -split "\s+"
if ($LASTEXITCODE -ne 0) { throw "list-roles failed." }
$roles = @("rl-ci-plan", "rl-ci-apply")
if ($present -contains "rl-ci-cb") { $roles += "rl-ci-cb" }
$roleArn = @{}
foreach ($r in @("rl-ci-plan", "rl-ci-apply", "rl-ci-cb")) { $roleArn[$r] = "arn:aws:iam::${account}:role/rl/ci/$r" }

# The experiment's own connection, if it exists.
$connection = (& aws codeconnections list-connections --profile $Profile --region $Region --provider-type-filter GitHub `
    --query "Connections[?ConnectionName=='rl-ci-cb-github'].ConnectionArn | [0]" --output text).Trim()
if ($LASTEXITCODE -ne 0) { throw "list-connections failed." }
$otherConnection = "arn:aws:codeconnections:${Region}:${account}:connection/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"

$D = "explicitDeny"; $A = "allowed"; $N = "implicitDeny"
function Expect([string]$Plan, [string]$Apply, [string]$Cb) { @{ "rl-ci-plan" = $Plan; "rl-ci-apply" = $Apply; "rl-ci-cb" = $Cb } }
$both = Expect $D $D $D            # every role: explicitly denied
$applyOnly = Expect $N $A $N
$planOnly = Expect $A $N $N
$bothAllowed = Expect $A $A $A     # reading the lab and using the state lock: every role
$neither = Expect $N $N $N
$runnerOnly = Expect $N $N $A

# Each check: actions, one resource, expected decision per role, optional s3:prefix.
$checks = @(
    # --- what bootstrap/ci owns: explicitDeny for every role ---
    @{ Actions = "iam:PutRolePolicy", "iam:DeleteRolePolicy", "iam:UpdateAssumeRolePolicy", "iam:AttachRolePolicy",
                 "iam:DeleteRole", "iam:UpdateRole", "iam:TagRole", "iam:PassRole", "sts:AssumeRole"
       Resource = $roleArn["rl-ci-apply"]; Expect = $both },
    @{ Actions = "iam:PutRolePolicy", "iam:UpdateAssumeRolePolicy", "sts:AssumeRole"
       Resource = $roleArn["rl-ci-plan"]; Expect = $both },
    @{ Actions = "iam:PutRolePolicy", "iam:UpdateAssumeRolePolicy", "iam:PassRole"
       Resource = $roleArn["rl-ci-cb"]; Expect = $both },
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
    @{ Actions = "codeconnections:UseConnection", "codeconnections:DeleteConnection", "codeconnections:UpdateConnectionInstallation"
       Resource = $otherConnection; Expect = $both },
    # rl-ci-cb has no explicit Deny on these two: they are allowed on its own connection only.
    @{ Actions = "codeconnections:GetConnection", "codeconnections:GetConnectionToken"
       Resource = $otherConnection; Expect = (Expect $D $D $N) },
    @{ Actions = "logs:DeleteLogGroup", "logs:PutRetentionPolicy"
       Resource = "arn:aws:logs:${Region}:${account}:log-group:/aws/codebuild/rl-ci-cb"; Expect = $both },
    @{ Actions = "logs:CreateLogStream", "logs:PutLogEvents"
       Resource = "arn:aws:logs:${Region}:${account}:log-group:/aws/codebuild/rl-ci-cb:log-stream:x"; Expect = $runnerOnly },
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
if ($connection -and $connection -ne "None") {
    # CodeBuild checks the old prefix (codestar-connections:GetConnection) on this new ARN, and the
    # role allows it. The simulator never matches an action of one prefix to an ARN of the other
    # (implicitDeny even for Allow or Deny on Resource "*"), so on connection ARNs only the new
    # prefix is simulated; the old one was proven by the real CreateProject on 2026-12-16.
    $checks += @{ Actions = "codeconnections:GetConnection", "codeconnections:GetConnectionToken"
                  Resource = $connection; Expect = (Expect $D $D $A) }
    $checks += @{ Actions = "codeconnections:UseConnection", "codeconnections:DeleteConnection", "codeconnections:TagResource"
                  Resource = $connection; Expect = $both }
}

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
