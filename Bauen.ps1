param([string]$Output = "")
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$csc = Join-Path $env:WINDIR "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
if (-not (Test-Path -LiteralPath $csc)) { throw "Der Windows-.NET-Framework-Compiler wurde nicht gefunden." }
$version = & (Join-Path $root 'Pruefe-Version.ps1')
if (-not $Output) { $Output = Join-Path $root "dist/PDF-Werkbank-$version.exe" }
if ([IO.Path]::GetFileName($Output) -match '^PDF-Werkbank-[0-9]' -and [IO.Path]::GetFileName($Output) -ne "PDF-Werkbank-$version.exe") {
    throw 'Falsche Versionsnummer im Ausgabedateinamen.'
}
$Output = [IO.Path]::GetFullPath($Output)
New-Item -ItemType Directory -Force (Split-Path -Parent $Output) | Out-Null
$speechHost = Join-Path (Split-Path -Parent $Output) 'read_aloud.exe'
$speechAssembly = Join-Path $env:WINDIR 'Microsoft.NET/Framework64/v4.0.30319/WPF/System.Speech.dll'
& $csc /nologo /codepage:65001 /target:winexe /platform:x64 /optimize+ "/out:$speechHost" "/reference:$speechAssembly" /reference:System.Web.Extensions.dll (Join-Path $root 'SpeechHost.cs')
if ($LASTEXITCODE) { exit $LASTEXITCODE }
$refs = @("System.Drawing.dll","System.Windows.Forms.dll","System.Net.Http.dll",
          "System.IO.Compression.dll","System.IO.Compression.FileSystem.dll")
$resources = @("pdf_werkbank.py","ocr_languages.py","ocr_confidence.py","ocr_review_state.py","scan_review.py","read_aloud.py","ocr_text.py","ocr_glyphless.b64","ui_languages.json","release_notes.json","local_ai.py","shared_ai.py","document_assistant.py","assistant_actions.py","assistant_collection.py","online_updates.py","update_worker.py","pdf-werkbank.ico","page_tools.py","assistants.py","recovery.py","pdf_standards.py","document_review.py", "document_tools.py","filing.py","preferences.py","archive_run.py","form_run.py","scan_form.py","project_move.py","offline_tools.py","offline_tools_catalog.json","offline_readiness.py","office_export.py","intake.py","photos.py","invoice_validation.py","invoice_watch.py","plan_measure.py","work_backup.py","pdf_signatures.py","LICENSE","THIRD_PARTY.md","DEPENDENCIES.tsv")
$arguments = @("/nologo", "/codepage:65001", "/target:winexe", "/platform:x64", "/optimize+", "/out:$Output")
$arguments += "/win32icon:$(Join-Path $root 'pdf-werkbank.ico')"
$arguments += $refs | ForEach-Object { "/reference:$_" }
$arguments += $resources | ForEach-Object { "/resource:$(Join-Path $root $_),$_" }
$arguments += "/resource:${speechHost},read_aloud.exe"
$arguments += (Join-Path $root "Launcher.cs")
& $csc @arguments
if ($LASTEXITCODE) { exit $LASTEXITCODE }
if ([Diagnostics.FileVersionInfo]::GetVersionInfo($Output).ProductVersion -cne $version) {
    throw 'Versionsnummer der erzeugten EXE stimmt nicht.'
}
Get-Item -LiteralPath $Output
