$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$webSource = Join-Path $projectRoot 'console/apps/web'
$buildTarget = Join-Path $projectRoot ('.test-runs/ml-web-build-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $buildTarget | Out-Null
# Explicit allowlist: no .env, deployment metadata, existing .next or customer data.
foreach ($name in @('src', 'package.json', 'next.config.js', 'next-env.d.ts', 'tsconfig.json', 'tailwind.config.js', 'postcss.config.js', '.eslintrc.json')) {
    Copy-Item -LiteralPath (Join-Path $webSource $name) -Destination $buildTarget -Recurse
}
New-Item -ItemType Junction -Path (Join-Path $buildTarget 'node_modules') -Target (Join-Path $webSource 'node_modules') | Out-Null
Push-Location $buildTarget
try {
    node -e "require.resolve('typescript'); require.resolve('@types/react/package.json'); require.resolve('@types/node/package.json')"
    if ($LASTEXITCODE -ne 0) { throw 'Required build dependencies unavailable; refusing automatic installation' }
    # Exact package.json build command, with the already installed Next entrypoint.
    # pnpm 12 may auto-install in a standalone copy; avoid changing shared dependencies.
    # Windows PowerShell treats native stderr as an error record. Capture the
    # complete compiler diagnostics before deciding from the process exit code.
    $ErrorActionPreference = 'Continue'
    node (Join-Path $webSource 'node_modules/next/dist/bin/next') build *> (Join-Path $buildTarget 'build.log')
    $buildExit = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    Get-Content -LiteralPath (Join-Path $buildTarget 'build.log')
    Write-Output "Isolated build evidence: $buildTarget"
    if ($buildExit -ne 0) { throw "Next build failed with exit $buildExit" }
} finally {
    Pop-Location
}
