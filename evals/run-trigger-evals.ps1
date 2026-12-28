[CmdletBinding()]
param(
    [string]$CasesPath,
    [string]$PredictionsPath,
    [switch]$ValidateOnly,
    [switch]$StrictRecords,
    [ValidateRange(0.0, 1.0)]
    [double]$MinimumAccuracy = 1.0
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

if ([string]::IsNullOrWhiteSpace($CasesPath)) {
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

    $items = [System.Collections.Generic.List[object]]::new()
    $lineNumber = 0
    foreach ($line in [System.IO.File]::ReadAllLines((Resolve-Path -LiteralPath $Path))) {
        $lineNumber++
        if ([string]::IsNullOrWhiteSpace($line)) { continue }
        try {
            # On Windows PowerShell, inlining the conversion would keep a row of objects nested.
            $jsonOptions = @{}
            if ($StrictRecords -and $PSVersionTable.PSVersion.Major -ge 7) {
                $jsonOptions.NoEnumerate = $true
            }
            $decoded = ConvertFrom-Json -InputObject $line @jsonOptions
            if ($StrictRecords) {
                $decodedItems = @($decoded)
                if ($null -eq $decoded -or $decodedItems.Count -eq 0) {
                    throw 'Expected a JSON object or a flat array of objects.'
                }
                foreach ($item in $decodedItems) {
                    if ($item -isnot [System.Management.Automation.PSCustomObject]) {
                        throw 'Expected a JSON object or a flat array of objects.'
                    }
                    $items.Add($item)
                }
            } else {
                $items.AddRange(@($decoded))
            }
        } catch {
            throw "Invalid JSON at ${Path}:$lineNumber — $($_.Exception.Message)"
        }
    }
    return $items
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

$caseById = @{}
foreach ($case in $cases) {
    $propertyNames = $case.PSObject.Properties.Name
    foreach ($field in @('case_id', 'prompt', 'expected_skill', 'category')) {
        if ($propertyNames -notcontains $field) {
            throw "Case is missing '$field': $($case | ConvertTo-Json -Compress)"
        }
    }
    $caseId = [string]$case.case_id
    if ([string]::IsNullOrWhiteSpace($caseId)) { throw 'case_id cannot be empty.' }
    if ($caseById.ContainsKey($caseId)) { throw "Duplicate case_id: $caseId" }
    $expected = Normalize-Skill $case.expected_skill
    if ($allowedSkills -notcontains $expected) { throw "Invalid expected_skill in ${caseId}: $expected" }
    if ([string]::IsNullOrWhiteSpace([string]$case.prompt)) { throw "Empty prompt in case: $caseId" }
    $caseById[$caseId] = $case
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

$missing = @($caseById.Keys | Where-Object { -not $predictionById.ContainsKey($_) } | Sort-Object)
$extra = @($predictionById.Keys | Where-Object { -not $caseById.ContainsKey($_) } | Sort-Object)
if ($missing.Count -gt 0) { throw "Missing predictions: $($missing -join ', ')" }
if ($extra.Count -gt 0) { throw "Unknown prediction case_ids: $($extra -join ', ')" }

$results = @(foreach ($case in $cases) {
    $caseId = [string]$case.case_id
    $expected = Normalize-Skill $case.expected_skill
    $predicted = $predictionById[$caseId]
    [pscustomobject]@{
        case_id = $caseId
        category = [string]$case.category
        expected = $expected
        predicted = $predicted
        correct = ($expected -eq $predicted)
    }
})

$correctCount = @($results | Where-Object correct).Count
$accuracy = $correctCount / $results.Count
Write-Host ("Accuracy: {0}/{1} ({2:P2})" -f $correctCount, $results.Count, $accuracy)
Write-Host 'Confusion counts:'
$results | Group-Object expected, predicted | Sort-Object Name | ForEach-Object {
    $first = $_.Group[0]
    Write-Host ("  {0} -> {1}: {2}" -f $first.expected, $first.predicted, $_.Count)
}

$mismatches = @($results | Where-Object { -not $_.correct })
if ($mismatches.Count -gt 0) {
    Write-Host 'Mismatches:'
    $mismatches | Format-Table case_id, category, expected, predicted -AutoSize
}

if ($accuracy -lt $MinimumAccuracy) {
    Write-Error ("Accuracy {0:P2} is below required {1:P2}." -f $accuracy, $MinimumAccuracy)
    exit 1
}

exit 0
