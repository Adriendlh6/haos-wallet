# Publie docs/wiki vers le wiki GitHub (haos-wallet.wiki.git).
# Prérequis : créer une première page via l’UI GitHub une fois
# (https://github.com/Adriendlh6/haos-wallet/wiki → Create the first page).
$ErrorActionPreference = "Stop"
$root = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
if (-not (Test-Path (Join-Path $root "docs\wiki\Home.md"))) {
  $root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
}
$src = Join-Path $root "docs\wiki"
$tmp = Join-Path $env:TEMP "haos-wallet.wiki-publish"
if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }

git ls-remote "https://github.com/Adriendlh6/haos-wallet.wiki.git" HEAD | Out-Null
if ($LASTEXITCODE -ne 0) {
  Write-Error "Wiki GitHub pas encore initialisé. Ouvrez https://github.com/Adriendlh6/haos-wallet/wiki et créez la première page (Home), puis relancez."
}

git clone "https://github.com/Adriendlh6/haos-wallet.wiki.git" $tmp
Copy-Item (Join-Path $src "*.md") $tmp -Force
Set-Location $tmp
git add *.md
git status --short
git commit -m "Sync tutoriels depuis docs/wiki" --allow-empty
git push origin HEAD
Write-Host "Wiki publié : https://github.com/Adriendlh6/haos-wallet/wiki"
