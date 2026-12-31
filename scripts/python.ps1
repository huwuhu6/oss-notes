# Use a matching Windows interpreter without modifying PATH.
$version = (Get-Content -LiteralPath "$PSScriptRoot\..\.python-version" -Raw).Trim()
foreach ($command in Get-Command python.exe -All -ErrorAction SilentlyContinue) {
    $exe = Get-Item -LiteralPath $command.Source
    if ($exe.VersionInfo.ProductVersion -like "$version.*") {
        & $exe.FullName -X utf8 @args
        exit $LASTEXITCODE
    }
}
throw "Python $version was not found on PATH. Run the command with its full interpreter path."
