const { app, BrowserWindow, ipcMain, dialog } = require("electron");
const { spawn } = require("child_process");
const http = require("http");
const net = require("net");
const path = require("path");

let backendProcess = null;
let mainWindow = null;

function findFreePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.unref();
    srv.on("error", reject);
    srv.listen(0, "127.0.0.1", () => {
      const { port } = srv.address();
      srv.close(() => resolve(port));
    });
  });
}

function waitForBackend(url, timeoutMs = 25000) {
  const start = Date.now();
  return new Promise((resolve, reject) => {
    const probe = () => {
      const req = http.get(url, (res) => {
        res.resume();
        if (res.statusCode && res.statusCode < 500) {
          resolve();
        } else {
          retry();
        }
      });
      req.on("error", retry);
      req.setTimeout(1500, () => {
        req.destroy();
        retry();
      });
    };
    const retry = () => {
      if (Date.now() - start > timeoutMs) {
        reject(new Error("后端服务启动超时"));
      } else {
        setTimeout(probe, 250);
      }
    };
    probe();
  });
}

function startBackend(port) {
  const dataDir = app.getPath("userData");
  const env = {
    ...process.env,
    SOULSTEALER_PORT: String(port),
    SOULSTEALER_DATA_DIR: dataDir,
  };

  if (process.env.ELECTRON_DEV === "1" || !app.isPackaged) {
    const repoRoot = path.resolve(__dirname, "..");
    backendProcess = spawn(
      "uv",
      ["run", "python", "app/desktop_entry.py", "--host", "127.0.0.1", "--port", String(port)],
      { cwd: repoRoot, env, stdio: "inherit" }
    );
  } else {
    const binName = process.platform === "win32" ? "soulstealer-backend.exe" : "soulstealer-backend";
    const binPath = path.join(process.resourcesPath, "backend", binName);
    backendProcess = spawn(binPath, ["--host", "127.0.0.1", "--port", String(port)], {
      cwd: path.join(process.resourcesPath, "backend"),
      env,
      stdio: "ignore",
      windowsHide: true,
    });
  }

  backendProcess.on("exit", (code) => {
    backendProcess = null;
    if (code && code !== 0 && !app.isQuitting) {
      dialog.showErrorBox("服务异常", `内阁演推引擎意外退出（代码 ${code}）。`);
    }
  });
}

function stopBackend() {
  if (backendProcess) {
    try {
      backendProcess.kill();
    } catch (_) {}
    backendProcess = null;
  }
}

async function createWindow() {
  const port = await findFreePort();
  startBackend(port);

  const baseUrl = `http://127.0.0.1:${port}`;
  await waitForBackend(`${baseUrl}/api/state`);

  mainWindow = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1120,
    minHeight: 720,
    title: "叫魂 · 乾隆三十三年",
    icon: path.join(__dirname, "build", "icon.png"),
    backgroundColor: "#141618",
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  await mainWindow.loadURL(baseUrl);
  mainWindow.on("closed", () => {
    mainWindow = null;
  });
}

ipcMain.handle("quit-app", () => {
  app.quit();
});

app.on("before-quit", () => {
  app.isQuitting = true;
  stopBackend();
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") {
    app.quit();
  }
});

app.whenReady().then(async () => {
  try {
    await createWindow();
  } catch (err) {
    dialog.showErrorBox("启动失败", String(err && err.message ? err.message : err));
    app.quit();
  }

  app.on("activate", async () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      await createWindow();
    }
  });
});
