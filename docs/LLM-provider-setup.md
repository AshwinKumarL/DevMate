# DevMate provider setup

Checked against provider documentation on 2026-12-09. Free hosted inference has
usage limits; no unlimited free hosted service is assumed by DevMate.

## GroqCloud free-tier test configuration

1. Sign in at https://console.groq.com/ and use the free plan.
2. Open https://console.groq.com/keys and select Create API Key. Keep the full key private.
3. Edit the repository's ignored `.env`. Replace all four settings together:

```dotenv
DEVMATE_LLM_API_KEY=<complete Groq API key>
DEVMATE_LLM_MODEL=openai/gpt-oss-20b
DEVMATE_LLM_URL=https://api.groq.com/openai/v1/chat/completions
DEVMATE_LLM_PROTOCOL=chat_completions
```

4. Close the running source DevMate window, then launch from the repository:

```powershell
.\.venv\Scripts\python.exe -m backend.desktop_session
```

Process environment values override `.env`. If that PowerShell session still holds
old OpenAI settings, clear them before launch or open a fresh PowerShell window:

```powershell
Remove-Item Env:DEVMATE_LLM_API_KEY -ErrorAction SilentlyContinue
Remove-Item Env:DEVMATE_LLM_MODEL -ErrorAction SilentlyContinue
Remove-Item Env:DEVMATE_LLM_URL -ErrorAction SilentlyContinue
Remove-Item Env:DEVMATE_LLM_PROTOCOL -ErrorAction SilentlyContinue
```

Groq's model supports strict JSON schema, but real schema acceptance and model quality
must still be tested using the account's key. Do not use provider-hosted built-in tools:
DevMate interprets structured proposals and invokes only its local registered adapters.
No automatic switch between providers or retry after quota exhaustion occurs.

Account-specific limits: https://console.groq.com/settings/limits
Reference: https://console.groq.com/docs/rate-limits
Strict schema: https://console.groq.com/docs/structured-outputs
Compatibility: https://console.groq.com/docs/openai

## OpenAI billing alternative

1. Sign in at https://platform.openai.com/ using the account that owns the API key.
2. Select the organization/project associated with that key.
3. Open https://platform.openai.com/settings/organization/billing/overview.
4. Select Add payment details and enter payment information yourself.
5. Buy an initial credit balance. Current minimum purchase: USD 5. Disable auto-reload
   if you want a manual initial top-up, then review and confirm the purchase yourself.
6. Allow a few minutes for the balance to update. Check organization/project/key spend
   limits if inference still reports quota errors despite a positive balance.
7. Keep the existing OpenAI key if it belongs to the funded organization/project.
   Use protocol=responses and https://api.openai.com/v1/responses, then restart DevMate.

API billing is separate from ChatGPT billing. If an eligible API-credit grant appears
on your account, claim/check it before buying credits; do not assume a ChatGPT plan
automatically supplies usable API credit. A successful model-list call proves key
access, not funded inference. Keys identify access; credits are not stored in the key.

Official instructions:
https://help.openai.com/en/articles/8264644-setting-up-and-managing-prepaid-api-billing
https://help.openai.com/en/articles/6614457-troubleshooting-api-usage-and-spend-limits

## Live acceptance still required

Ask an arbitrary question, a contextual follow-up, and a current Python-version query.
Then exercise approval, denial, cancellation during inference, and reconnect recovery.
Conversational text must not be shown as verified execution. See Ashwin's integration
handoff. Groq transport unit/integration tests use MockTransport; they do not prove
live provider account access, inference quality, or free-tier availability.

## Implementation evidence

Added selectable responses/chat_completions protocol with the same strict Turn
validation, bounded context, deadlines, response size limit, local approval/registry
enforcement and quota errors. No credentials or private .env values were changed.
Full Python suite: **57 passed in 7.39s**. git diff --check passed. No desktop-owned
files changed. No Groq key was available for a real Groq inference test.
