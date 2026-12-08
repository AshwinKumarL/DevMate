import { app, BrowserWindow, ipcMain, screen } from "electron";
import path from "node:path";

let mainWindow: BrowserWindow | null = null;
let miniChatWindow: BrowserWindow | null = null;

const DEV_SERVER_URL = process.env.VITE_DEV_SERVER_URL || "http://localhost:5173";

function getAppUrl(view: "main" | "mini"): string {
  if (!app.isPackaged) {
    return `${DEV_SERVER_URL}/?view=${view}`;
  }
  return `file://${path.join(__dirname, "../dist/index.html")}?view=${view}`;
}

function createMainWindow(): void {
  mainWindow = new BrowserWindow({
    width: 960,
    height: 700,
    minWidth: 640,
    minHeight: 480,
    title: "DevMate",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  mainWindow.loadURL(getAppUrl("main"));
  mainWindow.on("closed", () => {
    mainWindow = null;
  });
}

function createMiniChatWindow(): void {
  const { width, height } = screen.getPrimaryDisplay().workAreaSize;
  const miniWidth = 360;
  const miniHeight = 460;

  miniChatWindow = new BrowserWindow({
    width: miniWidth,
    height: miniHeight,
    x: width - miniWidth - 20,
    y: height - miniHeight - 20,
    frame: false,
    alwaysOnTop: true,
    resizable: false,
    skipTaskbar: true,
    title: "DevMate Mini",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  miniChatWindow.loadURL(getAppUrl("mini"));
  miniChatWindow.on("closed", () => {
    miniChatWindow = null;
  });
}

ipcMain.handle("devmate:toggle-mini-chat", () => {
  if (!miniChatWindow) {
    createMiniChatWindow();
    return true;
  }
  if (miniChatWindow.isVisible()) {
    miniChatWindow.hide();
    return false;
  }
  miniChatWindow.show();
  return true;
});

app.whenReady().then(() => {
  createMainWindow();
  createMiniChatWindow();

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createMainWindow();
    }
  });
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") {
    app.quit();
  }
});
