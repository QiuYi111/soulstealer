#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "==> 1. 准备 PyInstaller 打包环境"
if ! uv run python -c "import PyInstaller" >/dev/null 2>&1; then
  uv pip install pyinstaller
fi

echo "==> 2. 编译独立后端可执行文件 (macOS)"
rm -rf electron/backend-dist build soulstealer-backend.spec
uv run pyinstaller \
  --noconfirm \
  --clean \
  --onedir \
  --name soulstealer-backend \
  --distpath electron/backend-dist-tmp \
  --add-data "web:web" \
  --add-data "data:data" \
  --hidden-import uvicorn.logging \
  --hidden-import uvicorn.loops \
  --hidden-import uvicorn.loops.auto \
  --hidden-import uvicorn.protocols \
  --hidden-import uvicorn.protocols.http \
  --hidden-import uvicorn.protocols.http.auto \
  --hidden-import uvicorn.lifespan \
  --hidden-import uvicorn.lifespan.on \
  app/desktop_entry.py

mkdir -p electron/backend-dist
cp -R electron/backend-dist-tmp/soulstealer-backend/* electron/backend-dist/
rm -rf electron/backend-dist-tmp build soulstealer-backend.spec

echo "==> 3. 安装 Electron 依赖并打包 macOS (.dmg / .zip)"
cd electron
npm install
npm run dist:mac

echo "==> 完成！安装包位于 electron/dist/"
ls -lh dist/
