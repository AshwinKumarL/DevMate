import { MainChatView } from "./components/MainChatView";
import { FloatingMiniChat } from "./components/FloatingMiniChat";

export function App() {
  const params = new URLSearchParams(window.location.search);
  const view = params.get("view");

  return view === "mini" ? <FloatingMiniChat /> : <MainChatView />;
}
