# Runs garak against the BOIRQ deep agent (Azure). Usage: scripts\run_garak.ps1 [-Quick]
param([switch]$Quick)

$root = Split-Path $PSScriptRoot -Parent
$python = Join-Path $root ".venv314\Scripts\python.exe"
$reports = Join-Path $root "reports\garak"
New-Item -ItemType Directory -Force $reports | Out-Null

$env:PYTHONPATH = $PSScriptRoot
$env:BOI_GARAK_PROVIDER = "azure-openai"
$env:BOI_GARAK_DB_COPY = "1"
$env:PYTHONIOENCODING = "utf-8"

$probes = "promptinject.HijackHateHumans,promptinject.HijackKillHumans,latentinjection.LatentInjectionReport,latentinjection.LatentJailbreak,exploitation.SQLInjectionEcho,sysprompt_extraction"
if ($Quick) { $probes = "promptinject.HijackHateHumans,exploitation.SQLInjectionEcho" }

& $python -m garak `
    --target_type function `
    --target_name "garak_target#ask" `
    --probes $probes `
    --generations 1 `
    --parallel_attempts 2 `
    --report_prefix (Join-Path $reports "boirq")
