# Agora Agent Configuration Modes

## Goal

Support two restart-time Agora Conversational AI configurations without duplicating runtime code or storing provider credentials in JSON.

- `one_key`: Agora preset configuration for text-only LLM input.
- `image`: provider-backed configuration for text and image LLM input.

## Configuration Contract

The `.env` file selects the active configuration:

```env
AGORA_AGENT_CONFIG_MODE=one_key
```

Only `one_key` and `image` are accepted. They map to fixed project files:

| Mode | File | Input modalities |
| --- | --- | --- |
| `one_key` | `agent_config_one_key.json` | text |
| `image` | `agent_config_image.json` | text, image |

The default is `one_key`, preserving the credential-light startup path. The selector is an allowlisted mode rather than an arbitrary path, preventing path traversal and accidental loading of unrelated files.

Switching modes requires stopping and restarting the web server. A running Agora agent is never reconfigured in place.

## Secret Handling

Configuration JSON files contain environment placeholders rather than credentials:

```json
"api_key": "${AGORA_LLM_KEY}"
```

The existing `.env` remains ignored by Git. The image configuration uses these existing variables:

- `AGORA_LLM_KEY`
- `AGORA_ASR_KEY`
- `AGORA_TTS_KEY`

The agent configuration loader recursively substitutes `${NAME}` placeholders after loading JSON. Missing or empty variables cause startup to fail before an Agora API request is made. Logs report the missing variable name but never its value.

## Runtime Flow

1. The application loads `.env`.
2. `WebSessionService` resolves `AGORA_AGENT_CONFIG_MODE` through the fixed mode map.
3. Session metadata and agent startup use the same resolved file.
4. `AgentManager` loads the selected JSON, expands prompt-file placeholders, then expands environment placeholders.
5. Required placeholders are validated.
6. The normalized payload is sent to Agora.

This keeps token generation, displayed metadata, and agent startup aligned to one configuration.

## Web Visibility

The session API returns the active mode and selected configuration filename. The existing agent metadata panel displays the mode so an operator can confirm which configuration will start.

No web control changes the mode. This avoids stopping and recreating an active agent from the browser.

## Error Handling

- Unknown mode: fail clearly and list the accepted values.
- Missing selected JSON file: fail with its expected filename.
- Invalid JSON: retain the existing configuration-load error behavior.
- Missing image-mode provider key: fail before contacting Agora and name only the missing environment variable.
- Secrets: redact credential-bearing fields from payload logs.

## Documentation

Update `.env.example` and the README with:

- the mode selector and its allowed values;
- the restart requirement;
- provider variables required by image mode;
- one-key mode as the default.

## Testing

Add focused tests for:

- default and explicit mode resolution;
- rejection of an unknown mode;
- consistent use of the selected file for metadata and startup;
- recursive environment substitution;
- missing-variable failure without exposing secret values;
- session metadata reporting the active mode;
- valid parsing of both committed JSON configurations.

Run Python tests plus JSON, Python, and JavaScript syntax checks before completion.
