$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $RootDir

Write-Host "==> 1. 准备 PyInstaller 打包环境"
uv run python -c "import PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) {
  uv pip install pyinstaller
}

Write-Host "==> 2. 编译独立后端可执行文件 (Windows)"
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue electron\backend-dist, electron\backend-dist-tmp, build, soulstealer-backend.spec

uv run pyinstaller `
  --noconfirm `
  --clean `
  --onedir `
  --noconsole `
  --name soulstealer-backend `
  --distpath electron\backend-dist-tmp `
  --add-data "web;web" `
  --add-data "data;data" `
  --hidden-import uvicorn.logging `
  --hidden-import uvicorn.loops `
  --hidden-import uvicorn.loops.auto `
  --hidden-import uvicorn.protocols `
  --hidden-import uvicorn.protocols.http `
  --hidden-import uvicorn.protocols.http.auto `
  --hidden-import uvicorn.lifespan `
  --hidden-import uvicorn.lifespan.on `
  app\desktop_entry.py

New-Item -ItemType Directory -Force -Path electron\backend-dist | Out-Null
Copy-Item -Recurse -Force electron\backend-dist-tmp\soulstealer-backend\* electron\backend-dist\
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue electron\backend-dist-tmp, build, soulstealer-backend.spec

Write-Host "==> 3. 安装 Electron 依赖并打包 Windows (.exe)"
Set-Location electron
npm install
npm run dist:win

Write-Host "==> 完成！安装包位于 electron\dist\"
Get-ChildItem dist\
