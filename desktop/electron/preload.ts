import { contextBridge, ipcRenderer } from "electron";

// Context-isolated preload bridge: exposes only narrow, safe methods.
contextBridge.exposeInMainWorld("devmateBridge", {
  getAppVersion: (): Promise<string> => ipcRenderer.invoke("devmate:get-app-version"),
  setMiniMode: (enabled: boolean): Promise<boolean> =>
    ipcRenderer.invoke("devmate:set-mini-mode", Boolean(enabled)),
});
