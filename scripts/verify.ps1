param(
    [string]$Python = "",
    [string]$Pnpm = "pnpm",
    [switch]$SkipFrontend,
    [switch]$SkipBuild
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not $Python) {
    $venvPython = Join-Path $root ".venv\Scripts\python.exe"
    if (Test-Path $venvPython) { $Python = $venvPython } else { $Python = "python" }
}

function Invoke-VerifyStep {
    param([string]$Name, [scriptblock]$Action)
    Write-Host ""
    Write-Host "== $Name =="
    & $Action
    if ($LASTEXITCODE -ne 0) { throw "$Name 失败（exit code $LASTEXITCODE）" }
}

try {
    Invoke-VerifyStep "Python 语法检查" { & $Python -m compileall -q backend\app eval }
    Invoke-VerifyStep "后端测试" { & $Python -m pytest -c backend\pyproject.toml -q backend\tests }
    Invoke-VerifyStep "评测数据集 dry-run" { & $Python -m eval.harness --dry-run --report eval/reports/latest.md }
    if (-not $SkipFrontend) {
        Push-Location (Join-Path $root "frontend")
        try {
            Invoke-VerifyStep "前端 TypeScript 检查" { & $Pnpm typecheck }
            if (-not $SkipBuild) {
                Invoke-VerifyStep "前端生产构建" { & $Pnpm build }
            }
        } finally {
            Pop-Location
        }
    }
    Write-Host ""
    Write-Host "全部本地验收通过。"
} catch {
    Write-Error $_
    exit 1
}

