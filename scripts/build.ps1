# Construit les images depuis le dernier commit. Docker refuse les fichiers gérés par OneDrive
# (« invalid file request ») : l'archive Git évite ce problème et garantit un contenu versionné.
param([ValidateSet("bot", "app")][string[]]$Targets = @("bot", "app"))
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot)
$archive = Join-Path $env:TEMP "maintidoc-context.tar"
git archive --format=tar --output=$archive HEAD
if ($LASTEXITCODE) { throw "git archive a échoué." }
try {
    foreach ($target in $Targets) {
        # cmd transmet le fichier sans conversion de texte, contrairement au pipeline PowerShell 5.1.
        cmd /c "docker build --target $target -t maintidoc-${target}:4.0 - < `"$archive`""
        if ($LASTEXITCODE) { throw "La construction de maintidoc-$target a échoué." }
    }
} finally { Remove-Item -LiteralPath $archive }
