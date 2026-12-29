# Installs or updates Job Desk on Windows. Needs no administrator rights. Your data is kept elsewhere, so it is never touched.
# Use: open PowerShell and paste   irm https://raw.githubusercontent.com/mithilyr/job-desk/main/get.ps1 | iex
& {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    $folder = if ($env:JOB_DESK_FOLDER) { $env:JOB_DESK_FOLDER } else { Join-Path $HOME 'job-desk' }

    function Test-Python {
        foreach ($c in @(@('py', '-3'), @('python'))) {
            if (Get-Command $c[0] -ErrorAction SilentlyContinue) {
                $rest = @($c | Select-Object -Skip 1) + @('-c', '"import sys; sys.exit(sys.version_info < (3, 10))"')
                $p = Start-Process $c[0] -ArgumentList $rest -Wait -PassThru -WindowStyle Hidden
                if ($p.ExitCode -eq 0) { return $true }
            }
        }
        return $false
    }

    if (-not (Test-Python)) {
        Write-Host 'Job Desk needs Python, which is free.'
        if ((Get-Command winget -ErrorAction SilentlyContinue) -and (Read-Host 'Install it now? (y/n)') -match '^y') {
            winget install --exact --id Python.Python.3.13 --scope user --accept-package-agreements --accept-source-agreements
            $env:Path = [Environment]::GetEnvironmentVariable('Path', 'User') + ';' + [Environment]::GetEnvironmentVariable('Path', 'Machine')
        }
        if (-not (Test-Python)) {
            Write-Host 'Get Python from https://www.python.org/downloads/, tick "Add python.exe to PATH", then paste the same line again.'
            return
        }
    }
    if (Test-Path (Join-Path $folder '.git')) {
        Write-Host "$folder is a git copy. Update it with 'git pull', then run install.bat."
        return
    }

    Write-Host 'Downloading Job Desk.'
    $temp = Join-Path ([IO.Path]::GetTempPath()) ('job-desk-' + [guid]::NewGuid())
    New-Item -ItemType Directory $temp | Out-Null
    try {
        Invoke-WebRequest 'https://github.com/mithilyr/job-desk/archive/refs/heads/main.zip' -OutFile "$temp\a.zip" -UseBasicParsing
        Expand-Archive "$temp\a.zip" $temp
        New-Item -ItemType Directory $folder -Force | Out-Null
        Copy-Item "$temp\job-desk-main\*" $folder -Recurse -Force
    } finally { Remove-Item $temp -Recurse -Force -ErrorAction SilentlyContinue }
    $env:JOB_DESK_NO_PAUSE = '1'
    try { & cmd /c "`"$folder\install.bat`"" } finally { Remove-Item Env:JOB_DESK_NO_PAUSE }
}
