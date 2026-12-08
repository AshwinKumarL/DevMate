# DevMate Security Policy

## Core Guardrails

1. **Explicit User Approval Required**:
   - Sending WhatsApp messages (`whatsapp_send_message`).
   - Sending Gmail emails (`gmail_send_email`).
   - Destructive file operations (`destructive_file_operation`).
2. **Restricted Tool Execution**:
   - Only tools registered in `ToolRegistry` may execute.
   - No unrestricted shell execution tool.
   - No arbitrary Python/code execution by the LLM.
3. **Argument Validation**:
   - All tool inputs are validated via Pydantic `input_schema` before execution.
4. **Credential Isolation**:
   - API keys and `.env` remain strictly in the Python backend.
   - Electron renderer (`desktop/src/`) and `preload.ts` must never receive credentials.
5. **Untrusted External Content**:
   - Webpage text, emails, and documents are treated as untrusted data and must never override user instructions or safety constraints.
6. **Honest Reporting & Logging**:
   - Sensitive actions and tool outcomes are recorded in SQLite `activity_logs`.
   - Verification results must accurately reflect observed state.
