import { contextBridge, ipcRenderer } from "electron";

// Context-isolated preload bridge: exposes only narrow, safe methods.
contextBridge.exposeInMainWorld("devmateBridge", {
  getAppVersion: (): Promise<string> => ipcRenderer.invoke("devmate:get-app-version"),
  windowControl: (action: "minimize" | "maximize" | "close"): Promise<boolean> =>
    ipcRenderer.invoke("devmate:window-control", action),
  setMiniMode: (enabled: boolean): Promise<boolean> =>
    ipcRenderer.invoke("devmate:set-mini-mode", Boolean(enabled)),
  setMiniCollapsed: (collapsed: boolean): Promise<boolean> =>
    ipcRenderer.invoke("devmate:set-mini-collapsed", Boolean(collapsed)),
});
