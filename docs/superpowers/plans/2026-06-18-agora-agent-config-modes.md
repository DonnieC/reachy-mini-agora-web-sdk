# Agora Agent Configuration Modes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a restart-time `one_key`/`image` selector that safely loads the corresponding Agora agent JSON and resolves image-mode provider credentials from `.env`.

**Architecture:** A focused `agent_config.py` module owns the allowlisted mode-to-file mapping, and `WebSessionService` uses it for token generation, metadata, and agent startup. `AgentManager` recursively expands `${ENV_VAR}` values and rejects unresolved secrets before any Agora request. Both JSON files remain commit-safe, and the web page reports the active mode.

**Tech Stack:** Python 3.12, FastAPI, pytest, JSON, vanilla JavaScript, Agora Conversational AI REST API

---

## File Structure

- Create `src/reachy_mini_agora_web_sdk/agent_config.py`: resolve and validate the selected mode and project JSON path.
- Create `tests/test_agent_config.py`: test mode resolution and environment substitution behavior.
- Create `tests/test_web_session_service.py`: test selected-config metadata and startup wiring.
- Modify `src/reachy_mini_agora_web_sdk/agent_manager.py`: recursively resolve environment placeholders and fail safely.
- Modify `src/reachy_mini_agora_web_sdk/web_session_service.py`: use one resolved config consistently and expose mode metadata.
- Modify `agent_config_one_key.json`: retain the Agora preset text-only payload in valid, formatted JSON.
- Modify `agent_config_image.json`: replace provider credentials with environment placeholders.
- Delete `agent_config.json`: remove the obsolete single-config filename.
- Modify `static/web_rtc/index.html`: add active config mode and filename fields.
- Modify `static/web_rtc/app.js`: render active config metadata.
- Modify `.env.example`: document mode and image provider variables.
- Modify `README.md`: document selection, restart behavior, and requirements.

### Task 1: Add the Allowlisted Configuration Resolver

**Files:**
- Create: `src/reachy_mini_agora_web_sdk/agent_config.py`
- Create: `tests/test_agent_config.py`

- [ ] **Step 1: Write failing resolver tests**

```python
from pathlib import Path

import pytest

from reachy_mini_agora_web_sdk.agent_config import resolve_agent_config


def test_resolve_agent_config_defaults_to_one_key(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("AGORA_AGENT_CONFIG_MODE", raising=False)
    selection = resolve_agent_config(tmp_path)
    assert selection.mode == "one_key"
    assert selection.path == tmp_path / "agent_config_one_key.json"


def test_resolve_agent_config_selects_image(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("AGORA_AGENT_CONFIG_MODE", "image")
    selection = resolve_agent_config(tmp_path)
    assert selection.mode == "image"
    assert selection.path == tmp_path / "agent_config_image.json"


def test_resolve_agent_config_rejects_unknown_mode(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("AGORA_AGENT_CONFIG_MODE", "custom.json")
    with pytest.raises(ValueError, match="one_key, image"):
        resolve_agent_config(tmp_path)
```

- [ ] **Step 2: Run tests and verify they fail**

Run: `reachy_mini_env/bin/python -m pytest tests/test_agent_config.py -v`

Expected: collection fails because `reachy_mini_agora_web_sdk.agent_config` does not exist.

- [ ] **Step 3: Implement the resolver**

```python
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


AGENT_CONFIG_FILES = {
    "one_key": "agent_config_one_key.json",
    "image": "agent_config_image.json",
}


@dataclass(frozen=True)
class AgentConfigSelection:
    mode: str
    path: Path


def resolve_agent_config(app_root: Path) -> AgentConfigSelection:
    mode = os.getenv("AGORA_AGENT_CONFIG_MODE", "one_key").strip().lower() or "one_key"
    filename = AGENT_CONFIG_FILES.get(mode)
    if filename is None:
        allowed = ", ".join(AGENT_CONFIG_FILES)
        raise ValueError(f"Invalid AGORA_AGENT_CONFIG_MODE {mode!r}; expected one of: {allowed}")
    return AgentConfigSelection(mode=mode, path=app_root / filename)
```

- [ ] **Step 4: Run resolver tests**

Run: `reachy_mini_env/bin/python -m pytest tests/test_agent_config.py -v`

Expected: 3 tests pass.

- [ ] **Step 5: Commit the resolver**

```bash
git add src/reachy_mini_agora_web_sdk/agent_config.py tests/test_agent_config.py
git commit -m "Add Agora agent config mode resolver"
```

### Task 2: Resolve Environment Placeholders Safely

**Files:**
- Modify: `src/reachy_mini_agora_web_sdk/agent_manager.py`
- Modify: `tests/test_agent_config.py`

- [ ] **Step 1: Add failing substitution tests**

```python
import json

from reachy_mini_agora_web_sdk.agent_manager import AgentManager


def test_agent_manager_expands_nested_environment_values(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("AGORA_LLM_KEY", "llm-secret")
    config = tmp_path / "agent.json"
    config.write_text(json.dumps({"properties": {"llm": {"api_key": "${AGORA_LLM_KEY}"}}}))

    manager = AgentManager("app", "api", "secret", str(config))

    assert manager.agent_config == {"properties": {"llm": {"api_key": "llm-secret"}}}


def test_agent_manager_rejects_missing_environment_value(monkeypatch, tmp_path: Path, caplog) -> None:
    monkeypatch.delenv("AGORA_TTS_KEY", raising=False)
    config = tmp_path / "agent.json"
    config.write_text(json.dumps({"properties": {"tts": {"params": {"key": "${AGORA_TTS_KEY}"}}}}))

    manager = AgentManager("app", "api", "secret", str(config))

    assert manager.agent_config is None
    assert "AGORA_TTS_KEY" in caplog.text
    assert "${AGORA_TTS_KEY}" not in caplog.text
```

- [ ] **Step 2: Run the tests and verify failure**

Run: `reachy_mini_env/bin/python -m pytest tests/test_agent_config.py -v`

Expected: the resolved key remains `${AGORA_LLM_KEY}` and the missing variable is not rejected.

- [ ] **Step 3: Implement recursive environment rendering**

Add an `AgentConfigError` and call `_render_environment_placeholders()` after `_render_prompt_placeholders()` in `load_config()`:

```python
class AgentConfigError(ValueError):
    """Raised when an agent configuration cannot be rendered safely."""


def _render_environment_placeholders(self) -> None:
    if not isinstance(self.agent_config, dict):
        return

    pattern = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")

    def replace(value: str) -> str:
        missing: list[str] = []

        def repl(match: re.Match[str]) -> str:
            name = match.group(1)
            rendered = os.getenv(name, "")
            if not rendered:
                missing.append(name)
                return ""
            return rendered

        result = pattern.sub(repl, value)
        if missing:
            raise AgentConfigError(f"Missing required environment variable: {missing[0]}")
        return result

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            return {key: walk(value) for key, value in node.items()}
        if isinstance(node, list):
            return [walk(value) for value in node]
        if isinstance(node, str):
            return replace(node)
        return node

    self.agent_config = walk(self.agent_config)
```

Import `os`, catch `AgentConfigError` separately in `load_config()`, log only `str(error)`, set `self.agent_config = None`, and return `False`.

- [ ] **Step 4: Generalize log redaction and test it**

Add a test asserting nested keys named `api_key`, `key`, `token`, `api_secret`, and `authorization` become `***MASKED***`. Replace the path-specific sanitizer with a recursive walk that masks those case-insensitive names while preserving non-secret fields.

- [ ] **Step 5: Run substitution and redaction tests**

Run: `reachy_mini_env/bin/python -m pytest tests/test_agent_config.py -v`

Expected: all tests pass and no captured log contains a secret value.

- [ ] **Step 6: Commit environment rendering**

```bash
git add src/reachy_mini_agora_web_sdk/agent_manager.py tests/test_agent_config.py
git commit -m "Resolve agent config secrets from environment"
```

### Task 3: Wire the Selection Through the Web Session

**Files:**
- Modify: `src/reachy_mini_agora_web_sdk/web_session_service.py`
- Create: `tests/test_web_session_service.py`

- [ ] **Step 1: Write failing session metadata tests**

Create temporary one-key and image JSON files, monkeypatch the module's application root helper, and assert:

```python
def test_session_reports_selected_agent_config(monkeypatch, config_root: Path) -> None:
    monkeypatch.setenv("AGORA_AGENT_CONFIG_MODE", "image")
    monkeypatch.setenv("AGORA_APP_ID", "app-id")
    monkeypatch.setenv("AGORA_Reachy_mini_USER_ID", "12345")
    service = WebSessionService(app_root=config_root)

    payload = service.get_session_payload()

    assert payload["agentConfigMode"] == "image"
    assert payload["agentConfigFile"] == "agent_config_image.json"
    assert payload["agentName"] == "image-agent"
```

Also add a test asserting an invalid mode becomes an HTTP 400 response detail rather than silently falling back.

- [ ] **Step 2: Run session tests and verify failure**

Run: `reachy_mini_env/bin/python -m pytest tests/test_web_session_service.py -v`

Expected: failure because `WebSessionService` does not accept `app_root` and does not report config mode.

- [ ] **Step 3: Use one resolved selection everywhere**

Change construction to accept an optional root for tests and add a resolver wrapper:

```python
def __init__(self, app_root: Path | None = None) -> None:
    self._app_root = app_root or Path(__file__).resolve().parents[2]
    self._agent_start_lock = threading.Lock()
    self._agent_started = False
    self._agent_manager = None
    self._last_session = {}

def _resolve_agent_config(self) -> AgentConfigSelection:
    try:
        return resolve_agent_config(self._app_root)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
```

Use `selection.path` for agent UID resolution, metadata, existence checks, and `AgentManager(config_file=...)`. Add these fields to session payload:

```python
"agentConfigMode": selection.mode,
"agentConfigFile": selection.path.name,
```

- [ ] **Step 4: Test that startup receives the selected path**

Patch `AgentManager` with a fake that records `config_file`; call `start_agent()` after creating session metadata; assert it receives `agent_config_image.json` when mode is `image`.

- [ ] **Step 5: Run session tests**

Run: `reachy_mini_env/bin/python -m pytest tests/test_web_session_service.py -v`

Expected: all tests pass.

- [ ] **Step 6: Commit session wiring**

```bash
git add src/reachy_mini_agora_web_sdk/web_session_service.py tests/test_web_session_service.py
git commit -m "Select Agora agent config from environment"
```

### Task 4: Sanitize and Validate Both Agent JSON Files

**Files:**
- Delete: `agent_config.json`
- Modify: `agent_config_one_key.json`
- Modify: `agent_config_image.json`
- Modify: `tests/test_agent_config.py`

- [ ] **Step 1: Add committed-config validation tests**

```python
@pytest.mark.parametrize(
    ("filename", "modalities"),
    [
        ("agent_config_one_key.json", ["text"]),
        ("agent_config_image.json", ["text", "image"]),
    ],
)
def test_committed_agent_configs_are_valid(filename: str, modalities: list[str]) -> None:
    root = Path(__file__).resolve().parents[1]
    payload = json.loads((root / filename).read_text(encoding="utf-8"))
    assert payload["properties"]["llm"]["input_modalities"] == modalities
```

Add a recursive assertion that no JSON string contains the current values of `AGORA_LLM_KEY`, `AGORA_ASR_KEY`, or `AGORA_TTS_KEY`.

- [ ] **Step 2: Run config tests and verify the image config fails the secret check**

Run: `reachy_mini_env/bin/python -m pytest tests/test_agent_config.py -v`

Expected: failure because the image configuration contains an inline TTS credential.

- [ ] **Step 3: Replace image-mode credentials with placeholders**

Use exactly these fields in `agent_config_image.json`:

```json
"llm": {
  "api_key": "${AGORA_LLM_KEY}"
},
"asr": {
  "params": {
    "api_key": "${AGORA_ASR_KEY}"
  }
},
"tts": {
  "params": {
    "key": "${AGORA_TTS_KEY}"
  }
}
```

Preserve all non-secret endpoint, model, voice, group, modality, and behavior settings from the user's two files. Format both files with `python -m json.tool` semantics and retain `one_key` as text-only with its `preset` field.

- [ ] **Step 4: Run JSON and config tests**

Run:

```bash
reachy_mini_env/bin/python -m json.tool agent_config_one_key.json >/dev/null
reachy_mini_env/bin/python -m json.tool agent_config_image.json >/dev/null
reachy_mini_env/bin/python -m pytest tests/test_agent_config.py -v
```

Expected: both JSON checks and all tests pass.

- [ ] **Step 5: Commit both safe configurations**

```bash
git add agent_config.json agent_config_one_key.json agent_config_image.json tests/test_agent_config.py
git commit -m "Add safe one-key and image agent configs"
```

### Task 5: Display the Active Mode in the Web UI

**Files:**
- Modify: `static/web_rtc/index.html`
- Modify: `static/web_rtc/app.js`

- [ ] **Step 1: Add stable metadata elements**

Add two entries to the existing `<dl class="meta">`:

```html
<div>
  <dt>Config mode</dt>
  <dd id="agent-config-mode">-</dd>
</div>
<div>
  <dt>Config file</dt>
  <dd id="agent-config-file">-</dd>
</div>
```

- [ ] **Step 2: Render the session fields**

Add element references and update `renderSessionMetadata()`:

```javascript
const agentConfigModeEl = document.getElementById("agent-config-mode");
const agentConfigFileEl = document.getElementById("agent-config-file");

function renderSessionMetadata(data) {
  setText(agentNameEl, data.agentName);
  setText(agentConfigModeEl, data.agentConfigMode);
  setText(agentConfigFileEl, data.agentConfigFile);
  setText(configuredAgentIdEl, data.configuredAgentId, "Not set");
  setText(agentRtcUidEl, data.agentRtcUid);
  setText(runtimeAgentIdEl, null, "Not started");
}
```

Update the script cache-busting query string.

- [ ] **Step 3: Run frontend syntax and element checks**

Run:

```bash
node --check static/web_rtc/app.js
rg -n "agent-config-(mode|file)" static/web_rtc/index.html static/web_rtc/app.js
```

Expected: JavaScript syntax passes and both IDs appear in HTML and JavaScript.

- [ ] **Step 4: Commit UI metadata**

```bash
git add static/web_rtc/index.html static/web_rtc/app.js
git commit -m "Show active Agora config mode"
```

### Task 6: Document Configuration and Perform End-to-End Verification

**Files:**
- Modify: `.env.example`
- Modify: `README.md`

- [ ] **Step 1: Document the environment contract**

Add to `.env.example`:

```env
# Agent config: one_key (default, text input) or image (text + image input)
# Restart the server after changing this value.
AGORA_AGENT_CONFIG_MODE=one_key

# Required only when AGORA_AGENT_CONFIG_MODE=image
AGORA_LLM_KEY=your_llm_provider_key
AGORA_ASR_KEY=your_asr_provider_key
AGORA_TTS_KEY=your_tts_provider_key
```

Update the README directory tree and configuration section to explain the two files, allowed mode values, default, image-mode keys, and restart requirement.

- [ ] **Step 2: Run the complete local verification suite**

Run:

```bash
reachy_mini_env/bin/python -m pytest -v
reachy_mini_env/bin/python -m json.tool agent_config_one_key.json >/dev/null
reachy_mini_env/bin/python -m json.tool agent_config_image.json >/dev/null
reachy_mini_env/bin/python -m compileall -q src
node --check static/web_rtc/app.js
git diff --check
```

Expected: all tests and syntax checks pass with no whitespace errors.

- [ ] **Step 3: Smoke-test one-key mode without starting an agent**

Run a short Python command that loads `.env`, constructs `WebSessionService`, and prints only `agentConfigMode` and `agentConfigFile`. Expected output identifies `one_key` and `agent_config_one_key.json` when the selector is unset or set to `one_key`.

- [ ] **Step 4: Smoke-test image mode without exposing keys**

Run the same metadata command with `AGORA_AGENT_CONFIG_MODE=image`. Expected output identifies `image` and `agent_config_image.json`; no credential values appear in output.

- [ ] **Step 5: Commit documentation**

```bash
git add .env.example README.md
git commit -m "Document Agora agent config selection"
```

- [ ] **Step 6: Review final diff and secret scan**

Run:

```bash
git status --short
git diff HEAD~5 --stat
rg -n 'eyJ[A-Za-z0-9_-]{20,}|YOUR_(LLM|ASR|TTS)_PROVIDER_API_KEY' --glob '!reachy_mini_env/**' .
```

Expected: only intentional files are changed, and no committed provider credential or legacy placeholder remains.
