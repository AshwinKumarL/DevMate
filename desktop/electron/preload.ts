import { contextBridge, ipcRenderer } from "electron";

// Expose only safe UI/window IPC controls. Never expose backend API keys here.
contextBridge.exposeInMainWorld("devmateElectron", {
  toggleMiniChat: (): Promise<boolean> => ipcRenderer.invoke("devmate:toggle-mini-chat"),
});
