import { app, BrowserWindow, ipcMain, screen, session, type Rectangle } from "electron";
import { randomBytes } from "node:crypto";
import { spawn, type ChildProcess } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { pathToFileURL } from "node:url";

let mainWindow: BrowserWindow | null = null;
let normalBounds: Rectangle | null = null;
let backendProcess: ChildProcess | null = null;
let isQuitting = false;
let packagedSessionToken: string | null = null;

const DEV_SERVER_URL = process.env.VITE_DEV_SERVER_URL || "http://localhost:5173";
const BACKEND_ORIGIN = "http://127.0.0.1:8000";
const BACKEND_HEALTH_URL = `${BACKEND_ORIGIN}/api/health`;
const PACKAGED_RENDERER = path.join(__dirname, "../dist/index.html");

function authenticatedHealthCheck(token: string): Promise<boolean> {
  return new Promise((resolve) => {
    const request = http.get(BACKEND_HEALTH_URL, {
      timeout: 1000,
      headers: { Authorization: `Bearer ${token}` },
    }, (response) => {
      response.resume();
      resolve(response.statusCode === 200);
    });
    request.on("error", () => resolve(false));
    request.on("timeout", () => {
      request.destroy();
      resolve(false);
    });
  });
}

async function ensureBackendRunningInPackagedMode(): Promise<string | null> {
  if (!app.isPackaged) return null;
  const token = randomBytes(32).toString("base64url");
  const sidecarPath = path.join(process.resourcesPath, "backend", "devmate-backend.exe");
  if (!fs.existsSync(sidecarPath)) {
    console.error(`[DevMate] Bundled backend missing: ${sidecarPath}`);
    return null;
  }

  let exited = false;
  backendProcess = spawn(sidecarPath, [], {
    cwd: path.dirname(sidecarPath),
    env: { ...process.env, DEVMATE_SESSION_TOKEN: token },
    shell: false,
    windowsHide: true,
    stdio: "ignore",
  });
  backendProcess.once("error", (error) => {
    exited = true;
    console.error(`[DevMate] Failed to start local backend: ${error.message}`);
    backendProcess = null;
  });
  backendProcess.once("exit", (code) => {
    exited = true;
    if (!isQuitting) console.error(`[DevMate] Local backend exited (${code ?? "unknown"}).`);
    backendProcess = null;
  });

  const deadline = Date.now() + 15000;
  while (!isQuitting && !exited && Date.now() < deadline) {
    if (await authenticatedHealthCheck(token)) return token;
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  if (backendProcess && !backendProcess.killed) backendProcess.kill();
  backendProcess = null;
  console.error("[DevMate] Local backend did not become ready with the launched session credential.");
  return null;
}

function isTrustedRenderer(url: string): boolean {
  if (app.isPackaged) return url === pathToFileURL(PACKAGED_RENDERER).href;
  try {
    const actual = new URL(url);
    const expected = new URL(DEV_SERVER_URL);
    return actual.origin === expected.origin && actual.pathname === expected.pathname;
  } catch {
    return false;
  }
}

function installPackagedApiCredential(token: string): void {
  packagedSessionToken = token;
  session.defaultSession.webRequest.onBeforeSendHeaders(
    { urls: [`${BACKEND_ORIGIN}/api/*`, "ws://127.0.0.1:8000/api/*"] },
    (details, callback) => {
      const headers = { ...details.requestHeaders };
      const destination = new URL(details.url);
      const targetWindow = mainWindow;
      const isV2TicketSocket = details.resourceType === "webSocket" &&
        destination.pathname === "/api/v2/agent/events";
      if (
        targetWindow &&
        details.webContentsId === targetWindow.webContents.id &&
        isTrustedRenderer(targetWindow.webContents.getURL()) &&
        destination.hostname === "127.0.0.1" &&
        destination.port === "8000" &&
        destination.pathname.startsWith("/api/") &&
        packagedSessionToken &&
        !isV2TicketSocket
      ) {
        headers.Authorization = `Bearer ${packagedSessionToken}`;
      }
      callback({ requestHeaders: headers });
    },
  );
}

function stopManagedBackend(): void {
  if (backendProcess && !backendProcess.killed) {
    backendProcess.kill();
    backendProcess = null;
  }
  packagedSessionToken = null;
}

function createMainWindow(): void {
  const area = screen.getPrimaryDisplay().workArea;
  const miniWidth = Math.min(area.width, Math.max(340, Math.min(760, Math.round(area.width * 0.46))));
  const fullWidth = Math.max(1, area.width - 24);
  const fullHeight = Math.max(1, area.height - 24);
  normalBounds = {
    x: area.x + Math.round((area.width - fullWidth) / 2),
    y: area.y + Math.round((area.height - fullHeight) / 2),
    width: fullWidth,
    height: fullHeight,
  };
  mainWindow = new BrowserWindow({
    frame: false,
    x: area.x + Math.round((area.width - miniWidth) / 2),
    y: area.y + 12,
    width: miniWidth,
    height: 288,
    minWidth: Math.min(340, area.width),
    minHeight: Math.min(92, area.height),
    title: "DevMate",
    show: false,
    backgroundColor: "#000000",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  mainWindow.setAlwaysOnTop(true, "floating");

  mainWindow.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  mainWindow.webContents.on("will-navigate", (event, targetUrl) => {
    if (!isTrustedRenderer(targetUrl)) event.preventDefault();
  });
  mainWindow.webContents.on("will-attach-webview", (event) => event.preventDefault());

  mainWindow.once("ready-to-show", () => {
    if (!isQuitting) mainWindow?.show();
  });
  mainWindow.webContents.on("did-fail-load", (_event, code, description, url) => {
    console.error(`[DevMate] Renderer load failed (${code}) at ${url}: ${description}`);
    if (!isQuitting) mainWindow?.show();
  });
  mainWindow.webContents.on("render-process-gone", (_event, details) => {
    console.error(`[DevMate] Renderer process exited: ${details.reason}`);
  });

  if (app.isPackaged) mainWindow.loadFile(PACKAGED_RENDERER);
  else mainWindow.loadURL(DEV_SERVER_URL);

  mainWindow.on("closed", () => { mainWindow = null; });
}

// Keep the renderer bridge narrow; never expose the bearer credential.
ipcMain.handle("devmate:get-app-version", () => app.getVersion());
ipcMain.handle("devmate:window-control", (_event, action: unknown) => {
  if (!mainWindow) return false;
  if (action === "minimize") mainWindow.minimize();
  else if (action === "close") mainWindow.close();
  else if (action === "maximize" && !mainWindow.isAlwaysOnTop()) {
    if (mainWindow.isMaximized()) mainWindow.unmaximize();
    else mainWindow.maximize();
  } else return false;
  return true;
});
ipcMain.handle("devmate:set-mini-mode", (_event, enabled: unknown) => {
  if (!mainWindow || typeof enabled !== "boolean") return false;
  if (enabled) {
    if (!mainWindow.isAlwaysOnTop()) {
      if (!mainWindow.isMaximized()) normalBounds = mainWindow.getBounds();
      else mainWindow.unmaximize();
    }
    const area = screen.getDisplayMatching(mainWindow.getBounds()).workArea;
    const width = Math.min(area.width, Math.max(340, Math.min(760, Math.round(area.width * 0.46))));
    const height = 288;
    mainWindow.setMinimumSize(Math.min(340, area.width), 92);
    mainWindow.setBounds({
      x: area.x + Math.round((area.width - width) / 2),
      y: area.y + 12,
      width,
      height,
    });
    mainWindow.setAlwaysOnTop(true, "floating");
  } else {
    mainWindow.setAlwaysOnTop(false);
    mainWindow.setMinimumSize(320, 240);
    if (normalBounds) mainWindow.setBounds(normalBounds);
    else mainWindow.setSize(1120, 780);
  }
  return enabled;
});
ipcMain.handle("devmate:set-mini-collapsed", (_event, collapsed: unknown) => {
  if (!mainWindow || typeof collapsed !== "boolean" || !mainWindow.isAlwaysOnTop()) return false;
  const area = screen.getDisplayMatching(mainWindow.getBounds()).workArea;
  const width = Math.min(area.width, Math.max(340, Math.min(760, Math.round(area.width * 0.46))));
  const height = collapsed ? 124 : 288;
  mainWindow.setMinimumSize(Math.min(340, area.width), collapsed ? 124 : 250);
  mainWindow.setBounds({
    x: area.x + Math.round((area.width - width) / 2),
    y: area.y + 12,
    width,
    height,
  });
  return true;
});

app.whenReady().then(async () => {
  const token = await ensureBackendRunningInPackagedMode();
  if (token) installPackagedApiCredential(token);
  createMainWindow();
  screen.on("display-metrics-changed", () => {
    if (!mainWindow || mainWindow.isDestroyed() || mainWindow.isMaximized()) return;
    const bounds = mainWindow.getBounds();
    const area = screen.getDisplayMatching(bounds).workArea;
    if (mainWindow.isAlwaysOnTop()) {
      const width = Math.min(area.width, Math.max(340, Math.min(760, Math.round(area.width * 0.46))));
      mainWindow.setMinimumSize(Math.min(340, area.width), 92);
      mainWindow.setBounds({
        x: area.x + Math.round((area.width - width) / 2),
        y: area.y + 12,
        width,
        height: Math.min(bounds.height, area.height),
      });
    } else {
      const width = Math.min(bounds.width, area.width);
      const height = Math.min(bounds.height, area.height);
      mainWindow.setBounds({
        width, height,
        x: Math.max(area.x, Math.min(bounds.x, area.x + area.width - width)),
        y: Math.max(area.y, Math.min(bounds.y, area.y + area.height - height)),
      });
    }
  });
  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0 && !isQuitting) createMainWindow();
  });
});

app.on("before-quit", () => {
  isQuitting = true;
  ipcMain.removeHandler("devmate:get-app-version");
  ipcMain.removeHandler("devmate:window-control");
  ipcMain.removeHandler("devmate:set-mini-mode");
  ipcMain.removeHandler("devmate:set-mini-collapsed");
  stopManagedBackend();
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") app.quit();
});
