import { app, BrowserWindow, ipcMain } from "electron";
import { spawn, type ChildProcess } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";

let mainWindow: BrowserWindow | null = null;
let backendProcess: ChildProcess | null = null;
let isQuitting = false;

const DEV_SERVER_URL = process.env.VITE_DEV_SERVER_URL || "http://localhost:5173";
const BACKEND_HEALTH_URL = "http://127.0.0.1:8000/api/health";

function isBackendReachable(): Promise<boolean> {
  return new Promise((resolve) => {
    const req = http.get(BACKEND_HEALTH_URL, { timeout: 1000 }, (res) => {
      res.resume();
      resolve(res.statusCode === 200);
    });
    req.on("error", () => resolve(false));
    req.on("timeout", () => {
      req.destroy();
      resolve(false);
    });
  });
}

async function ensureBackendRunningInPackagedMode(): Promise<void> {
  if (!app.isPackaged) return;
  if (await isBackendReachable()) return;

  // Look for a bundled PyInstaller backend sidecar inside resources/backend/.
  const sidecarPath = path.join(process.resourcesPath, "backend", "devmate-backend.exe");
  if (!fs.existsSync(sidecarPath)) {
    console.warn(
      `[DevMate] Bundled backend not found at ${sidecarPath}. UI will start in offline-ready mode.`
    );
    return;
  }

  backendProcess = spawn(sidecarPath, [], {
    cwd: path.dirname(sidecarPath),
    shell: false,
    windowsHide: true,
    stdio: "ignore",
  });
  backendProcess.on("exit", () => {
    backendProcess = null;
  });
}

function stopManagedBackend(): void {
  if (backendProcess && !backendProcess.killed) {
    backendProcess.kill();
    backendProcess = null;
  }
}

function createMainWindow(): void {
  mainWindow = new BrowserWindow({
    width: 980,
    height: 720,
    minWidth: 640,
    minHeight: 480,
    title: "DevMate",
    show: false,
    backgroundColor: "#020617",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  mainWindow.once("ready-to-show", () => {
    if (!isQuitting) {
      mainWindow?.show();
    }
  });

  mainWindow.webContents.on("did-fail-load", (_event, errorCode, errorDescription, validatedURL) => {
    console.error(
      `[DevMate] Failed to load renderer (${errorCode}) at ${validatedURL}: ${errorDescription}`
    );
    if (!isQuitting) {
      mainWindow?.show();
    }
  });

  mainWindow.webContents.on("render-process-gone", (_event, details) => {
    console.error(`[DevMate] Renderer process exited: ${details.reason}`);
  });

  if (!app.isPackaged) {
    mainWindow.loadURL(DEV_SERVER_URL);
  } else {
    mainWindow.loadFile(path.join(__dirname, "../dist/index.html"));
  }

  mainWindow.on("closed", () => {
    mainWindow = null;
  });
}

// Narrow, validated IPC bridge — never expose unrestricted Node/shell APIs.
ipcMain.handle("devmate:get-app-version", () => app.getVersion());

app.whenReady().then(async () => {
  await ensureBackendRunningInPackagedMode();
  createMainWindow();
  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0 && !isQuitting) {
      createMainWindow();
    }
  });
});

app.on("before-quit", () => {
  isQuitting = true;
  ipcMain.removeHandler("devmate:get-app-version");
  stopManagedBackend();
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") {
    app.quit();
  }
});
