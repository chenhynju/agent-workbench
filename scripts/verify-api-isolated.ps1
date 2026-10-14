$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$apiSource = Join-Path $projectRoot 'console/apps/api'
$buildTarget = Join-Path $projectRoot ('.test-runs/ml-api-build-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $buildTarget | Out-Null
foreach ($name in @('src', 'prisma', 'scripts', 'package.json', 'tsconfig.json', 'nest-cli.json')) {
    Copy-Item -LiteralPath (Join-Path $apiSource $name) -Destination $buildTarget -Recurse
}
New-Item -ItemType Junction -Path (Join-Path $buildTarget 'node_modules') -Target (Join-Path $apiSource 'node_modules') | Out-Null
Push-Location $buildTarget
try {
    # Exact installed package build command, without automatic package installation.
    node (Join-Path $apiSource 'node_modules/@nestjs/cli/bin/nest.js') build *> (Join-Path $buildTarget 'build.log')
    $buildExit = $LASTEXITCODE
    Get-Content -LiteralPath (Join-Path $buildTarget 'build.log')
    Write-Output "Isolated API build evidence: $buildTarget"
    if ($buildExit -ne 0) { throw "Nest build failed with exit $buildExit" }
} finally { Pop-Location }
