<#
.SYNOPSIS
  Probe 3 of Brief 5b: can this account run a CodeBuild build at all?

.DESCRIPTION
  Creates a throwaway IAM role and a CodeBuild project (no source, ARM_CONTAINER, small, buildspec
  "echo ok", logs to its own log group), starts one build and waits for it. Writes the masked result
  to docs/evidence/ci-probe/03-throwaway-build.txt, then deletes the project, the log group and the
  role again, also when a step fails.

  The role is trusted by codebuild.amazonaws.com only for this project (aws:SourceArn), the same
  shape bootstrap/ci uses, so a success here also shows that this trust policy works.

  Owner only, with admin credentials:
      $env:AWS_PROFILE = "<admin profile>"
      .\tools\probe.ps1
      Remove-Item Env:AWS_PROFILE

  -DryRun       read-only calls with any profile; prints what would be created.
  -CleanupOnly  deletes leftovers of an interrupted run and exits.

  Exit codes: 0 build SUCCEEDED; 2 no build quota (stop rule of the brief); 1 anything else.
  The script is ASCII on purpose: Windows PowerShell 5.1 reads files without a BOM as ANSI.
#>
[CmdletBinding()]
param(
    [switch]$DryRun,
    [switch]$CleanupOnly,
    [string]$Region = 'eu-north-1'
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 3

$Name      = 'rl-ci-probe'
$RolePath  = '/rl/probe/'
$LogGroup  = "/aws/codebuild/$Name"
$Image     = 'aws/codebuild/amazonlinux-aarch64-standard:3.0'
$Root      = Split-Path -Parent $PSScriptRoot
$TmpDir    = Join-Path $Root '.probe-tmp'          # ASCII path for file:// (gitignored)
$Evidence  = Join-Path $Root 'docs\evidence\ci-probe\03-throwaway-build.txt'
$script:AccountId = $null

function Hide-Id([string]$Text) {
    if ($script:AccountId) { $Text = $Text.Replace($script:AccountId, '<account-id>') }
    return ($Text -replace '(?<!\d)\d{12}(?!\d)', '<account-id>')
}

function Invoke-Aws([string[]]$AwsArgs) {
    # Native stderr must not turn into terminating errors; the exit code decides.
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $out = & aws @AwsArgs --region $Region 2>&1 | ForEach-Object { "$_" }
        $code = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prev
    }
    return [pscustomobject]@{ Code = $code; Text = (($out | Where-Object { $_ -ne $null }) -join "`n").Trim() }
}

function Write-Json([string]$FileName, $Object) {
    $path = Join-Path $TmpDir $FileName
    $json = $Object | ConvertTo-Json -Depth 10
    [IO.File]::WriteAllText($path, $json, (New-Object Text.UTF8Encoding $false))
    return "file://.probe-tmp/$FileName"
}

function Get-Leftovers {
    $left = @()
    if ((Invoke-Aws @('iam', 'get-role', '--role-name', $Name)).Code -eq 0) { $left += "role $Name" }
    $p = Invoke-Aws @('codebuild', 'batch-get-projects', '--names', $Name, '--query', 'length(projects)', '--output', 'text')
    if ($p.Code -eq 0 -and $p.Text -ne '0') { $left += "project $Name" }
    $g = Invoke-Aws @('logs', 'describe-log-groups', '--log-group-name-prefix', $LogGroup, '--query', 'length(logGroups)', '--output', 'text')
    if ($g.Code -eq 0 -and $g.Text -ne '0') { $left += "log group $LogGroup" }
    return $left
}

function Remove-Probe {
    $steps = [ordered]@{
        'delete project'     = @('codebuild', 'delete-project', '--name', $Name)
        'delete log group'   = @('logs', 'delete-log-group', '--log-group-name', $LogGroup)
        'delete role policy' = @('iam', 'delete-role-policy', '--role-name', $Name, '--policy-name', 'logs')
        'delete role'        = @('iam', 'delete-role', '--role-name', $Name)
    }
    $lines = @()
    foreach ($k in $steps.Keys) {
        $r = Invoke-Aws $steps[$k]
        $state = if ($r.Code -eq 0) { 'done' } elseif ($r.Text -match 'NoSuchEntity|ResourceNotFound|does not exist') { 'nothing to delete' } else { 'FAILED: ' + (Hide-Id $r.Text) }
        $lines += "  ${k}: $state"
    }
    return $lines
}

Push-Location $Root
try {
    $who = Invoke-Aws @('sts', 'get-caller-identity', '--output', 'json')
    if ($who.Code -ne 0) { throw "No AWS identity: $($who.Text)" }
    $ident = $who.Text | ConvertFrom-Json
    $script:AccountId = $ident.Account
    $caller = Hide-Id $ident.Arn
    Write-Host "Caller: $caller   Region: $Region"

    if ($CleanupOnly) {
        (Remove-Probe) | ForEach-Object { Write-Host $_ }
        exit 0
    }

    $left = @(Get-Leftovers)
    if ($left.Count -gt 0) {
        Write-Host "Leftovers of an earlier run exist: $($left -join ', '). Run .\tools\probe.ps1 -CleanupOnly first." -ForegroundColor Yellow
        exit 1
    }

    $projectArn = "arn:aws:codebuild:${Region}:$($script:AccountId):project/$Name"
    $trust = @{
        Version   = '2012-10-17'
        Statement = @(@{
            Sid       = 'CodeBuildForThisProjectOnly'
            Effect    = 'Allow'
            Principal = @{ Service = 'codebuild.amazonaws.com' }
            Action    = 'sts:AssumeRole'
            Condition = @{
                StringEquals = @{ 'aws:SourceAccount' = $script:AccountId }
                ArnEquals    = @{ 'aws:SourceArn' = $projectArn }
            }
        })
    }
    $logs = @{
        Version   = '2012-10-17'
        Statement = @(@{
            Sid      = 'OwnLogGroupOnly'
            Effect   = 'Allow'
            Action   = @('logs:CreateLogGroup', 'logs:CreateLogStream', 'logs:PutLogEvents')
            Resource = @(
                "arn:aws:logs:${Region}:$($script:AccountId):log-group:$LogGroup",
                "arn:aws:logs:${Region}:$($script:AccountId):log-group:${LogGroup}:log-stream:*"
            )
        })
    }
    $project = [ordered]@{
        name                   = $Name
        description            = 'Brief 5b probe 3. Throwaway: deleted by tools/probe.ps1 after one build.'
        source                 = @{ type = 'NO_SOURCE'; buildspec = "version: 0.2`nphases:`n  build:`n    commands:`n      - echo ok`n" }
        artifacts              = @{ type = 'NO_ARTIFACTS' }
        environment            = [ordered]@{
            type           = 'ARM_CONTAINER'
            image          = $Image
            computeType    = 'BUILD_GENERAL1_SMALL'
            privilegedMode = $false
        }
        serviceRole            = "arn:aws:iam::$($script:AccountId):role$RolePath$Name"
        timeoutInMinutes       = 5
        queuedTimeoutInMinutes = 5
        logsConfig             = @{
            cloudWatchLogs = @{ status = 'ENABLED'; groupName = $LogGroup }
            s3Logs         = @{ status = 'DISABLED' }
        }
    }

    if ($DryRun) {
        Write-Host "`nDry run: nothing is created. Would create:" -ForegroundColor Cyan
        Write-Host "role $RolePath$Name, trust:"; Write-Host (Hide-Id ($trust | ConvertTo-Json -Depth 10))
        Write-Host "inline policy 'logs':";        Write-Host (Hide-Id ($logs | ConvertTo-Json -Depth 10))
        Write-Host "project:";                     Write-Host (Hide-Id ($project | ConvertTo-Json -Depth 10))
        exit 0
    }

    New-Item -ItemType Directory -Force $TmpDir | Out-Null
    $report = New-Object System.Collections.Generic.List[string]
    $verdict = 'FAILED'
    $exitCode = 1
    $started = (Get-Date).ToUniversalTime()
    try {
        $r = Invoke-Aws @('iam', 'create-role', '--role-name', $Name, '--path', $RolePath,
            '--assume-role-policy-document', (Write-Json 'trust.json' $trust),
            '--max-session-duration', '3600', '--description', 'Brief 5b probe 3, throwaway')
        if ($r.Code -ne 0) { throw "create-role: $($r.Text)" }
        $r = Invoke-Aws @('iam', 'put-role-policy', '--role-name', $Name, '--policy-name', 'logs',
            '--policy-document', (Write-Json 'logs.json' $logs))
        if ($r.Code -ne 0) { throw "put-role-policy: $($r.Text)" }
        Write-Host 'Role created. Waiting for IAM to propagate ...'

        # A new role is not assumable by CodeBuild for a few seconds; create-project checks it.
        $projectInput = Write-Json 'project.json' $project
        for ($i = 1; $i -le 8; $i++) {
            Start-Sleep -Seconds 8
            $r = Invoke-Aws @('codebuild', 'create-project', '--cli-input-json', $projectInput, '--query', 'project.name', '--output', 'text')
            if ($r.Code -eq 0) { break }
            if ($r.Text -notmatch 'not authorized to perform: sts:AssumeRole') { break }
            Write-Host "  create-project attempt ${i}: role not assumable yet"
        }
        if ($r.Code -ne 0) { throw "create-project: $($r.Text)" }
        Write-Host 'Project created. Starting one build ...'

        $r = Invoke-Aws @('codebuild', 'start-build', '--project-name', $Name, '--query', 'build.id', '--output', 'text')
        if ($r.Code -ne 0) {
            $report.Add('start-build error:')
            $report.Add('  ' + (Hide-Id $r.Text))
            if ($r.Text -match 'Cannot have more than 0 builds in queue') {
                $verdict = 'NO-GO: the account has no build quota yet. Open a support case under "Account and billing" and stop (brief, Step 0).'
                $exitCode = 2
            }
            throw 'start-build failed'
        }
        $buildId = $r.Text
        Write-Host "Build $buildId started. Waiting ..."

        $build = $null
        $deadline = (Get-Date).AddMinutes(15)
        do {
            Start-Sleep -Seconds 10
            $r = Invoke-Aws @('codebuild', 'batch-get-builds', '--ids', $buildId, '--output', 'json')
            if ($r.Code -ne 0) { throw "batch-get-builds: $($r.Text)" }
            $build = ($r.Text | ConvertFrom-Json).builds[0]
            Write-Host "  phase $($build.currentPhase), status $($build.buildStatus)"
        } until ($build.buildComplete -or (Get-Date) -gt $deadline)

        $start = [datetime]$build.startTime
        $end = if ($build.PSObject.Properties['endTime'] -and $build.endTime) { [datetime]$build.endTime } else { $null }
        $report.Add("Build: $buildId")
        $report.Add("Status: $($build.buildStatus)")
        $report.Add("Environment: $($build.environment.type), $($build.environment.computeType), $($build.environment.image)")
        if ($end) {
            $secs = [int]($end - $start).TotalSeconds
            $report.Add("Duration: $secs s from start to end; billed as $([math]::Ceiling($secs / 60)) minute(s)")
        }
        $report.Add('Phases:')
        foreach ($ph in $build.phases) {
            $d = if ($ph.PSObject.Properties['durationInSeconds']) { "$($ph.durationInSeconds) s" } else { '' }
            $s = if ($ph.PSObject.Properties['phaseStatus']) { $ph.phaseStatus } else { '' }
            $report.Add(('  {0,-18} {1,-10} {2}' -f $ph.phaseType, $s, $d))
        }

        if ($build.PSObject.Properties['logs'] -and $build.logs.PSObject.Properties['streamName'] -and $build.logs.streamName) {
            $msg = $null
            for ($i = 1; $i -le 4 -and -not $msg; $i++) {
                Start-Sleep -Seconds 5
                $l = Invoke-Aws @('logs', 'get-log-events', '--log-group-name', $LogGroup, '--log-stream-name', $build.logs.streamName,
                    '--start-from-head', '--query', 'events[].message', '--output', 'text')
                if ($l.Code -eq 0 -and $l.Text) { $msg = $l.Text }
            }
            $report.Add('Build log:')
            if ($msg) { ($msg -split "`t|`n") | Where-Object { $_.Trim() } | ForEach-Object { $report.Add('  ' + (Hide-Id $_.TrimEnd())) } }
            else { $report.Add('  (no log events found)') }
        }

        if ($build.buildStatus -eq 'SUCCEEDED') { $verdict = 'GO: the account can run CodeBuild builds on ARM small.'; $exitCode = 0 }
        elseif (-not $build.buildComplete) { $verdict = 'FAILED: the build did not finish within 15 minutes.' }
        else { $verdict = "FAILED: build ended $($build.buildStatus)." }
    } catch {
        if ($_.Exception.Message -ne 'start-build failed') { $report.Add('Error: ' + (Hide-Id $_.Exception.Message)) }
    } finally {
        Write-Host 'Cleaning up ...'
        $cleanup = Remove-Probe
        if (Test-Path $TmpDir) { Remove-Item -Recurse -Force $TmpDir }
        $left = @(Get-Leftovers)

        $text = New-Object System.Collections.Generic.List[string]
        $text.Add('# Probe 3: throwaway CodeBuild build (tools/probe.ps1)')
        $text.Add("# Run: $($started.ToString('yyyy-MM-ddTHH:mm:ssZ')) by $caller, region $Region")
        $text.Add('')
        $text.Add("Verdict: $verdict")
        $text.Add("Project: $Name, NO_SOURCE, ARM_CONTAINER, BUILD_GENERAL1_SMALL, $Image, privileged mode off")
        $text.Add("Role: $RolePath$Name, trusted by codebuild.amazonaws.com with aws:SourceArn = the project")
        $text.Add('')
        foreach ($line in $report) { $text.Add($line) }
        $text.Add('')
        $text.Add('Cleanup:')
        foreach ($line in $cleanup) { $text.Add($line) }
        $text.Add($(if ($left.Count -eq 0) { '  nothing left behind' } else { "  LEFT BEHIND: $($left -join ', '). Run .\tools\probe.ps1 -CleanupOnly" }))
        $body = (Hide-Id (($text -join "`n") + "`n"))
        [IO.File]::WriteAllText($Evidence, $body, (New-Object Text.UTF8Encoding $false))

        Write-Host ''
        Write-Host $body
        Write-Host "Saved: docs\evidence\ci-probe\03-throwaway-build.txt"
    }
    exit $exitCode
} finally {
    Pop-Location
}
