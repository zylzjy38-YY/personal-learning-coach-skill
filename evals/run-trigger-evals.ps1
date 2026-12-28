[CmdletBinding()]
param(
    [string]$CasesPath,
    [string]$PredictionsPath,
    [switch]$ValidateOnly,
    [ValidateRange(0.0, 1.0)]
    [double]$MinimumAccuracy = 1.0,
    [switch]$StrictRecords
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# On WSL a general command search can scan every Windows mount in PATH.
# Resolve just the cmdlets for a standalone, profile-free file invocation.
if ($env:WSL_DISTRO_NAME -and $PSVersionTable.PSVersion.Major -ge 7 -and $IsLinux -and
    $MyInvocation.ScriptLineNumber -eq 0) {
    $startup = [Environment]::GetCommandLineArgs()
    $fileIndex = [Array]::IndexOf($startup, '-File')
    if ($fileIndex -gt 1 -and $fileIndex + 1 -lt $startup.Length) {
        $options = $startup[1..($fileIndex - 1)]
        $otherOptions = $options -notmatch '^-(NoProfile|NoLogo|NonInteractive)$'
        if (-not $otherOptions -and $options -contains '-NoProfile' -and
            [IO.Path]::GetFullPath($startup[$fileIndex + 1]) -ceq $PSCommandPath) {
            $null = $ExecutionContext.InvokeCommand.GetCommand('Test-Path', 'Cmdlet')
            $null = $ExecutionContext.InvokeCommand.GetCommand('ConvertFrom-Json', 'Cmdlet')
        }
    }
}

if (-not $PSBoundParameters.ContainsKey('CasesPath')) {
    $CasesPath = Join-Path $PSScriptRoot 'trigger-cases.jsonl'
}

$allowedSkills = @(
    'mathematics-learning-coach',
    'programming-language-learning-coach',
    'computer-science-learning-coach',
    '<none>'
)

function Read-JsonLines {
    param(
        [Parameter(Mandatory)][string]$Path,
        [switch]$StrictRecords
    )

    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw "JSONL file not found: $Path"
    }

    $resolved = Resolve-Path -LiteralPath $Path
    if ($resolved.Provider.Name -ne 'FileSystem') { throw "Not a filesystem path: $Path" }
    $resolvedPath = $resolved.ProviderPath
    $lineNumber = 0
    if (-not $StrictRecords) {
        # Release the file before decoding so existing callers can replace it.
        $items = [System.Collections.Generic.List[object]]::new()
        foreach ($line in [System.IO.File]::ReadAllLines($resolvedPath)) {
            $lineNumber++
            if ([string]::IsNullOrWhiteSpace($line)) { continue }
            try {
                # On Windows PowerShell, inlining the conversion would keep a row of objects nested.
                $decoded = ConvertFrom-Json -InputObject $line
                $items.AddRange(@($decoded))
            } catch {
                throw "Invalid JSON at ${Path}:$lineNumber — $($_.Exception.Message)"
            }
        }
        return $items
    }

    # Preserve the outer array until we can check each record. Windows PowerShell
    # already does this and has no -NoEnumerate switch.
    $jsonOptions = @{}
    if ($PSVersionTable.PSVersion.Major -ge 7) { $jsonOptions.NoEnumerate = $true }
    $reader = [System.IO.File]::OpenText($resolvedPath)
    try {
        while ($null -ne ($line = $reader.ReadLine())) {
            $lineNumber++
            if ([string]::IsNullOrWhiteSpace($line)) { continue }
            try {
                $decoded = ConvertFrom-Json -InputObject $line @jsonOptions
                $records = @($decoded)
                if ($records.Count -eq 0) { throw 'Expected a non-empty array of objects.' }
                foreach ($item in $records) {
                    if ($item -isnot [System.Management.Automation.PSCustomObject]) {
                        throw 'Expected a JSON object or a flat array of objects.'
                    }
                    $item
                }
            } catch {
                throw "Invalid JSON at ${Path}:$lineNumber - $($_.Exception.Message)"
            }
        }
    } finally {
        $reader.Dispose()
    }
}

function Normalize-Skill {
    param($Value)

    if ($null -eq $Value) { return '<none>' }
    $text = ([string]$Value).Trim()
    if ([string]::IsNullOrWhiteSpace($text) -or $text -eq 'none' -or $text -eq '<none>') {
        return '<none>'
    }
    return $text
}

$cases = @(Read-JsonLines -Path $CasesPath -StrictRecords:$StrictRecords)
if ($cases.Count -eq 0) { throw 'Trigger case set is empty.' }

$expectedById = @{}
foreach ($case in $cases) {
    $propertyNames = $case.PSObject.Properties.Name
    foreach ($field in @('case_id', 'prompt', 'expected_skill', 'category')) {
        if ($propertyNames -notcontains $field) {
            throw "Case is missing '$field': $($case | ConvertTo-Json -Compress)"
        }
    }
    $caseId = [string]$case.case_id
    if ([string]::IsNullOrWhiteSpace($caseId)) { throw 'case_id cannot be empty.' }
    if ($expectedById.ContainsKey($caseId)) { throw "Duplicate case_id: $caseId" }
    $expected = Normalize-Skill $case.expected_skill
    if ($allowedSkills -notcontains $expected) { throw "Invalid expected_skill in ${caseId}: $expected" }
    if ([string]::IsNullOrWhiteSpace([string]$case.prompt)) { throw "Empty prompt in case: $caseId" }
    $expectedById[$caseId] = $expected
}

Write-Host "Validated $($cases.Count) trigger cases."
$cases | Group-Object category | Sort-Object Name | ForEach-Object {
    Write-Host ("  {0}: {1}" -f $_.Name, $_.Count)
}

if ($ValidateOnly) { exit 0 }
if ([string]::IsNullOrWhiteSpace($PredictionsPath)) {
    throw 'Provide -PredictionsPath with actual target-model choices, or use -ValidateOnly for dataset validation only.'
}

$predictions = @(Read-JsonLines -Path $PredictionsPath -StrictRecords:$StrictRecords)
$predictionById = @{}
foreach ($prediction in $predictions) {
    $propertyNames = $prediction.PSObject.Properties.Name
    foreach ($field in @('case_id', 'predicted_skill')) {
        if ($propertyNames -notcontains $field) {
            throw "Prediction is missing '$field': $($prediction | ConvertTo-Json -Compress)"
        }
    }
    $caseId = [string]$prediction.case_id
    if ($predictionById.ContainsKey($caseId)) { throw "Duplicate prediction for case_id: $caseId" }
    $predicted = Normalize-Skill $prediction.predicted_skill
    if ($allowedSkills -notcontains $predicted) { throw "Invalid predicted_skill in ${caseId}: $predicted" }
    $predictionById[$caseId] = $predicted
}

# A case named "Keys" would hide the table's Keys property.
$missing = @(foreach ($id in $expectedById.psbase.Keys) {
    if (-not $predictionById.ContainsKey($id)) { $id }
})
if ($missing.Count -gt 0) { throw "Missing predictions: $(($missing | Sort-Object) -join ', ')" }

$extra = @(foreach ($id in $predictionById.psbase.Keys) {
    if (-not $expectedById.ContainsKey($id)) { $id }
})
if ($extra.Count -gt 0) { throw "Unknown prediction case_ids: $(($extra | Sort-Object) -join ', ')" }

$results = @(foreach ($case in $cases) {
    $caseId = [string]$case.case_id
    $expected = $expectedById[$caseId]
    $predicted = $predictionById[$caseId]
    [pscustomobject]@{
        case_id = $caseId
        category = [string]$case.category
        expected = $expected
        predicted = $predicted
        correct = ($expected -eq $predicted)
    }
})

$mismatches = @(foreach ($result in $results) {
    if (-not $result.correct) { $result }
})
$correctCount = $results.Count - $mismatches.Count
$accuracy = $correctCount / $results.Count
Write-Host ("Accuracy: {0}/{1} ({2:P2})" -f $correctCount, $results.Count, $accuracy)
Write-Host 'Confusion counts:'
$results | Group-Object expected, predicted | Sort-Object Name | ForEach-Object {
    $first = $_.Group[0]
    Write-Host ("  {0} -> {1}: {2}" -f $first.expected, $first.predicted, $_.Count)
}

if ($mismatches.Count -gt 0) {
    Write-Host 'Mismatches:'
    $mismatches | Format-Table case_id, category, expected, predicted -AutoSize
}

if ($accuracy -lt $MinimumAccuracy) {
    Write-Error ("Accuracy {0:P2} is below required {1:P2}." -f $accuracy, $MinimumAccuracy)
    exit 1
}

exit 0
