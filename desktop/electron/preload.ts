import { contextBridge, ipcRenderer } from "electron";

// Context-isolated preload bridge: exposes only narrow, safe methods.
contextBridge.exposeInMainWorld("devmateBridge", {
  getAppVersion: (): Promise<string> => ipcRenderer.invoke("devmate:get-app-version"),
});
