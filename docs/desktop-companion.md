# Desktop companion integration

The companion extends the existing Electron and React shell, Python runtime, provider adapters, and v2 task API.
The dashboard and Home remain the entry points. The new Chat history panel stores text per renderer origin and profile. A reopened chat displays its saved transcript and reuses its conversation ID. Model context can continue within the same runtime session. After a runtime restart, the saved transcript is visible, and the model starts with fresh context until retrieval is implemented. Private chats skip transcript and task recovery storage in the renderer. The configured provider still receives the turn and selected context. Source and packaged renderer profiles may have separate history.

| Capability | Existing foundation | Integration still needed |
| --- | --- | --- |
| Text and model providers | `backend/llm.py` and v2 task submission | Local inference adapter and local versus hosted selection. Measure response latency and context quality. |
| History and memory | Dashboard history and runtime context keyed by conversation ID | SQLite archive, searchable excerpts, durable context recovery and editable preferences. Define retention and deletion across both stores before migration. |
| Desktop pet and voice | Electron shell and Pet Settings preview | Tray and pet windows, monitor placement, mute, push to talk, wake detection, speech recognition and selectable spoken replies. Send transcripts through the existing submission flow. |
| Windows app capabilities | `backend/runtime_tools.py` and the UI Automation proof of concept | Register each supported operation with target resolution, permission rules and independent verification. Check actual controls and completion signals per app before claiming coverage. |
| Background tasks | Revisioned snapshots, approval, cancellation and reconnect in `backend/runtime_v2.py` | Separate long-lived observations from foreground chat. Emit a completion notification only when an observation verifies the outcome. |
| Check-ins | Existing settings and desktop host | Track unlocked active time and suppress during quiet hours, presentations and active conversations. Bind acceptance to an expiring suggestion before proposing an action. |

Keep transcript submission, model proposals, task events, and verified adapter results as separate interfaces. Introduce new IPC channels only for desktop features that need them. Keep typed input and v2 compatibility as acceptance gates for the voice path. Coordinate Electron and Windows adapter changes with Ashwin before integrating those stages.

Verify history across restarts and deletion, private sessions, speech without microphone recordings in history, monitor disconnection, quiet hours, ambiguous app targets, declined approvals, interrupted work, and unobservable completion. Measure idle and active CPU, RAM, VRAM and time to first spoken response on the development laptop and a lower tier machine. Validate actual app behavior per integration before publishing a support list.
