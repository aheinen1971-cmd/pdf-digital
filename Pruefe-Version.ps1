# SPDX-License-Identifier: AGPL-3.0-only
$ErrorActionPreference = 'Stop'
$app = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'pdf_werkbank.py') -Raw -Encoding utf8
$starter = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'Launcher.cs') -Raw -Encoding utf8
$tuples = [regex]::Matches($app, '(?m)^VERSION = \(([0-9]+), *([0-9]+), *([0-9]+)\)\r?$')
$versions = [regex]::Matches($starter, '(?m)^\s*(?:internal|private) const string Version = "([0-9]+\.[0-9]+\.[0-9]+)";\r?$')
if ($tuples.Count -ne 1 -or $versions.Count -ne 1) { throw 'Versionsnummer fehlt oder ist mehrdeutig.' }
$label = (1..3 | ForEach-Object { $tuples[0].Groups[$_].Value }) -join '.'
if ($label -cne $versions[0].Groups[1].Value) { throw "Versionskonflikt zwischen Programm und Starter ($label)." }
$news = Get-Content -Raw -Encoding utf8 -LiteralPath (Join-Path $PSScriptRoot 'release_notes.json') | ConvertFrom-Json
if ($news.version -cne $label) { throw 'Versionshinweise passen nicht zum Paket.' }
foreach ($language in 'de en-US fr es-ES nl it pt-PT pl cs da sv-SE nb-NO fi tr uk el ja ko ar he'.Split(' ')) {
    if ([string]::IsNullOrWhiteSpace($news.notes.$language)) { throw "Versionshinweis fehlt ($language)." }
}
$label
