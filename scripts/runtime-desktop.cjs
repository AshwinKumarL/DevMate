// Development entry point: reuse Ashwin's compiled main, preload and renderer.
const { app, session } = require("electron");
const origin = "http://127.0.0.1:8000";
const entry = origin + "/ui/";
const token = process.env.DEVMATE_SESSION_TOKEN;
delete process.env.DEVMATE_SESSION_TOKEN;
if (!token || process.env.VITE_DEV_SERVER_URL !== entry) throw Error("Use backend.desktop_session");

app.on("web-contents-created", (_, contents) => {
  contents.setWindowOpenHandler(() => ({ action: "deny" }));
  contents.on("will-navigate", (event) => event.preventDefault());
  contents.on("will-attach-webview", (event) => event.preventDefault());
  if (process.env.DEVMATE_SMOKE) {
    contents.once("did-finish-load", async () => {
      try {
        const report = await contents.executeJavaScript(`(async () => {
          const delay = () => new Promise(resolve => setTimeout(resolve, 50));
          const dashboard = [...document.querySelectorAll("button")].find(button =>
            button.textContent.trim().toUpperCase() === "DASHBOARD");
          if (!dashboard) throw Error("Dashboard navigation was not available");
          dashboard.click();
          await delay();
          const input = document.querySelector("form input");
          if (!input) throw Error("Dashboard message composer was not available");
          Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(input, "Python version");
          input.dispatchEvent(new Event("input", {bubbles:true}));
          await delay();
          document.querySelector("form").requestSubmit();
          for (let i=0; i<140; i++) {
            const reply = document.querySelector("main")?.innerText.match(/Verified Python [0-9.]+/);
            if (reply && document.body.innerText.includes("COMPLETED · VERIFIED")) return reply[0] + " (completed and verified)";
            await delay();
          }
          throw Error("Chat verification timed out: " + document.body.innerText);
        })()`);
        require("node:fs").writeFileSync(process.env.DEVMATE_SMOKE, report, { flag: "wx" });
        app.exit(0);
      } catch (error) {
        console.error(error.message);
        app.exit(1);
      }
    });
  }
});

app.whenReady().then(async () => {
  await session.defaultSession.clearCache();
  session.defaultSession.webRequest.onBeforeSendHeaders((details, callback) => {
    const url = new URL(details.url);
    const api = (url.origin === origin || url.origin === "ws://127.0.0.1:8000") && url.pathname.startsWith("/api/");
    const ticketedV2Socket = details.resourceType === "webSocket" && url.pathname === "/api/v2/agent/events";
    if (api && !ticketedV2Socket && details.webContents?.getURL() === entry) {
      details.requestHeaders.Authorization = "Bearer " + token;
    }
    callback({ requestHeaders: details.requestHeaders });
  });
});
require("../desktop/dist-electron/main.js");
