# Run from your own Windows PowerShell or PowerShell terminal.
# Initializes local Git metadata and updates Stage 00 records. Never pushes.
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$statePath = Join-Path $root 'PROJECT_STATE.json'
$state = Get-Content -LiteralPath $statePath -Raw -Encoding UTF8 | ConvertFrom-Json
if ($state.stage -ne '00' -or $state.review -ne 'PENDING') {
    throw 'This bootstrap is for Stage 00 with review pending only.'
}

Push-Location -LiteralPath $root
try {
    if (Test-Path -LiteralPath '.git') {
        throw 'Git metadata already exists. No records were changed.'
    }
    & git init --initial-branch=main
    if ($LASTEXITCODE -ne 0) { throw 'Git initialization failed. Records were not changed.' }
    $top = & git rev-parse --show-toplevel
    if ($LASTEXITCODE -ne 0 -or -not $top -or
        [IO.Path]::GetFullPath($top).TrimEnd('\', '/') -ne $root.TrimEnd('\', '/')) {
        throw 'Git repository root does not match the Chehra workspace.'
    }

    $state.status = 'AWAITING_REVIEW'
    $state.blockers = @($state.blockers | Where-Object { $_ -notmatch 'Git initialization denied' })
    $state.advance_allowed = $false
    $json = $state | ConvertTo-Json -Depth 10
    [IO.File]::WriteAllText($statePath, $json + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))

    $stagePath = Join-Path $root 'STAGE_CURRENT.md'
    $stage = Get-Content -LiteralPath $stagePath -Raw -Encoding UTF8
    $stage = $stage.Replace('Status **BLOCKED** for repository initialization. Charter prepared for independent review.',
                            'Status **AWAITING_REVIEW**. Git repository initialized. Charter prepared for independent review.')
    [IO.File]::WriteAllText($stagePath, $stage, [Text.UTF8Encoding]::new($false))

    $handoffPath = Join-Path $root 'HANDOFF.md'
    $handoff = Get-Content -LiteralPath $handoffPath -Raw -Encoding UTF8
    $handoff = $handoff.Replace('**Status BLOCKED** for Git initialization. Review pending. Commit unavailable.',
                                '**Status AWAITING_REVIEW**. Git initialized. Review pending. Commit not recorded.')
    $handoff = [regex]::Replace($handoff, '(?m)^Git initialization was retried and failed.*$',
        'Git is initialized locally. Run charter validation, commit the Stage 00 files and record the commit hash. The independent reviewer must approve the architecture, dependency graph and requirements. Keep advance_allowed false until all gates pass. Do not begin Stage 01.')
    [IO.File]::WriteAllText($handoffPath, $handoff, [Text.UTF8Encoding]::new($false))

    $evidencePath = Join-Path $root 'docs/stages/00/evidence.md'
    $evidence = Get-Content -LiteralPath $evidencePath -Raw -Encoding UTF8
    $evidence = $evidence.Replace('Date 2026-12-15. Status BLOCKED. Independent review pending. Commit unavailable.',
                                  'Date 2026-12-15. Git initialized. Independent review and commit pending.')
    $evidence = $evidence.Replace('Git metadata access and independent approval remain outstanding.',
                                  'Independent approval and commit remain outstanding.')
    if ($evidence -notmatch '## Local Git initialization verified') {
        $evidence += "`n## Local Git initialization verified`n`nRepository root verified by git rev-parse --show-toplevel. Independent review and commit remain pending.`n"
    }
    [IO.File]::WriteAllText($evidencePath, $evidence, [Text.UTF8Encoding]::new($false))

    & python -m unittest discover -s tests/charter -v
    if ($LASTEXITCODE -ne 0) { throw 'Charter validation failed. Review the evidence before committing.' }
    Write-Output 'Git initialized and Stage 00 records updated. No commit or push performed.'
} finally {
    Pop-Location
}
