# DevMate Tool Catalog

## Common Tool Contract

Defined in `shared/contracts/tool_contract.py` (`BaseTool`, `ToolResult`, `VerificationResult`, `ToolCategory`, `ToolExecutionStatus`).

Every tool must define:
- `name`: Unique snake_case identifier.
- `description`: Concise description for the LLM and logs.
- `category`: One of `computer`, `screen`, `window`, `applications`, `browser`.
- `requires_approval`: Boolean flag for sensitive actions.
- `input_schema`: Pydantic `BaseModel` subclass.
- `execute(params) -> ToolResult`
- `verify(params, result) -> VerificationResult`

## Planned MVP Tools

### Computer (`backend/tools/computer/`, Owner: Ash)
- `move_mouse`
- `click_mouse`
- `double_click`
- `right_click`
- `scroll_mouse`
- `type_text`
- `press_key`
- `hotkey`

### Window (`backend/tools/computer/`, Owner: Ash)
- `get_active_window`
- `list_open_windows`
- `switch_window`
- `minimize_window`
- `maximize_window`
- `close_window`

### Screen (`backend/tools/screen/`, Owner: Ash)
- `capture_screenshot`
- `read_screen_text`
- `inspect_ui_elements`

### Applications (`backend/tools/applications/`, Owner: Bal)
- `open_application`
- `inspect_application`
- Adapters for: Antigravity, Visual Studio Code, OpenCode, Codex (reusing Ash's computer/screen tools).

### Browser (`backend/tools/browser/`, Owner: Bal)
- `navigate_to`
- `search_google`
- `read_page`
- Limited WhatsApp & Gmail workflows (using existing authenticated sessions, explicit confirmation before sending).
