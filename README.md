# reachy-mini-agora-web-sdk

## 1. Project Overview
This project is a **Reachy Mini + Agora Conversational AI** conversation app, and now keeps only Web SDK RTC mode:

- Audio/video transmission is handled by Agora Web SDK in the browser.
- The page automatically joins/leaves the channel.
- Only Reachy Mini mic/cam/speaker are allowed (keyword matching; strict mode enabled by default).

## 2. Solution Architecture
![Solution Architecture](presentation/ppt_scheme_from_sketch.svg)

## 3. Directory Structure (Core)
```text
reachy-mini-agora-web-sdk/
├── .env
├── agent_config_one_key.json
├── agent_config_image.json
├── prompt.txt
├── README_CN.md / README.md
├── src/reachy_mini_agora_web_sdk/
│   ├── main.py
│   ├── web_rtc_server.py
│   ├── web_session_service.py
│   ├── web_datastream_processor.py
│   ├── web_motion_bridge.py
│   ├── moves.py
│   └── tools/
└── static/web_rtc/
    ├── index.html
    └── app.js
```

## 4. Configuration

### 4.1 Required environment variables in `.env`
- `AGORA_APP_ID`
- `AGORA_API_KEY`
- `AGORA_API_SECRET`
- `AGORA_APP_CERTIFICATE` (if set, backend signs RTC token)
- `AGORA_CHANNEL_NAME` (default: `reachy_conversation`)
- `AGORA_Reachy_mini_USER_ID` (required Web join UID)
- `AGORA_AGENT_CONFIG_MODE` (`one_key` by default, or `image`)

Valid `.env` path:
- `.env` in the project root
- You can start from `.env.example`.

### 4.2 Agent configuration modes

Set one mode in `.env`, then restart the server:

```env
AGORA_AGENT_CONFIG_MODE=one_key
```

- `one_key` loads `agent_config_one_key.json`. It uses the Agora preset and supports text input without provider keys.
- `image` loads `agent_config_image.json`. It supports text and image input and requires `AGORA_LLM_KEY`, `AGORA_ASR_KEY`, and `AGORA_TTS_KEY` in `.env`.

- Content requirement: provide a Start Body JSON that matches Agora ConvoAI `/join` schema.
- Recommended checks:
  - `properties.agent_rtc_uid` must not conflict with the user UID.
  - `properties.remote_rtc_uids` should include the Web join UID (this project uses `AGORA_Reachy_mini_USER_ID`).
  - If using an external prompt file, you can set `"{{prompt.txt}}"` as a placeholder (replaced at runtime).
- Reference:
  - https://docs.agora.io/en/conversational-ai/rest-api/agent/join
- Refer to the link above for these details.

## 5. Run Steps (Web SDK mode)

1. Prepare the Python environment first
Follow the official Reachy Mini installation guide before running this project. A minimal setup on macOS/Linux is:

On macOS, make sure the Python build matches your machine architecture. Check it with:
```bash
python3 -c "import platform; print(platform.machine())"
```

Possible outputs:
- `arm64` for Apple Silicon
- `x86_64` for Intel or Rosetta

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
uv python install 3.12 --default
```

Make sure Git and Git LFS are installed on your OS first, then run:

```bash
git lfs install
uv venv reachy_mini_env --python 3.12
source /path/to/reachy_mini_env/bin/activate
uv pip install "reachy-mini"
```

2. Clone the project into any location you want to use for development
```bash
cd /path/to/your/projects
git clone https://github.com/qiuyanli1990/reachy-mini-agora-web-sdk.git reachy-mini-agora-web-sdk
```

3. Start daemon (Terminal A)
```bash
source /path/to/venv/bin/activate
reachy-mini-daemon
```
> **Note:** If no physical Reachy Mini robot is connected, you will see the warning
> `Could not auto-enable daemon motor mode at startup`. This is expected and can be safely ignored
> when developing/testing without hardware.

4. Start app (Terminal B)
```bash
source /path/to/venv/bin/activate
cd /path/to/reachy-mini-agora-web-sdk
pip install -e .
python -m reachy_mini_agora_web_sdk.main --web-rtc-server
```

5. Open `http://localhost:8780` in browser
- Opening the page does not join the RTC channel.
- Click **Start ConvoAI** to join RTC, load the latest `.env` and selected agent JSON, and start the agent.
- Click **Stop ConvoAI** to stop the agent and leave RTC. The web server and Reachy daemon remain running.
- After editing `.env`, `prompt.txt`, or an agent JSON file, stop and start ConvoAI to apply the changes without restarting either server.

Alternative startup path:
- If the app has already been installed with `pip install -e .`, you can also open `http://localhost:8000`, find `reachy_mini_agora_web_sdk` in the Applications list, and turn it on from the Reachy Mini dashboard.
- That dashboard entry starts the same WebRTC server flow.

## Local Luma QR Check-In

This demo can identify a Luma guest and record a local check-in without Luma Plus. It does not update the guest's official check-in status in Luma.

1. Set `AGORA_AGENT_CONFIG_MODE=image` in `.env` so ConvoAI receives Reachy's camera images.
2. Start ConvoAI from the web app.
3. Say “check in” to Reachy.
4. When Reachy asks, hold the Luma QR code steady in front of the camera for up to 10 seconds.
5. After validation, Reachy announces whether the guest was checked in or had already checked in.

Records persist in `data/checkins.sqlite3`. Open the **Check-In** tab and select **Export Excel** to download the local records as `luma-checkins.xlsx`. Raw QR ticket keys and Luma debugging responses are not included in the workbook.

## 6. Runtime Behavior in Web Mode (Current)
- The page automatically requests media permission and enumerates devices.
- Reachy mic/cam/speaker are automatically bound.
- Channel join is automatic.
- **`/api/agora/agent/start` is triggered only after join succeeds**, to avoid first greeting before frontend is in channel.
- Remote audio is chunked by frontend and uploaded to `/api/motion/audio-chunk` for first-utterance and speaking head wobble.
- Datastream enters backend via `/api/datastream/message`, then matches `message.state` and tool-action pipeline.

## 7. Stop and Exit
- Press `Ctrl+C` in server terminal:
  - Stops web server.
  - Stops the agent started by this service (if running).
- Browser tab cannot be force-closed by server (browser security policy).
- Frontend detects backend disconnect and auto-leaves, stopping local tracks and RTC publishing.

## 8. Official References
- Reachy Mini SDK installation:
  - https://huggingface.co/docs/reachy_mini/SDK/installation
- Agora ConvoAI REST `/join`:
  - https://docs.agora.io/en/conversational-ai/rest-api/agent/join
- Agora account and authentication:
  - https://docs.agora.io/en/conversational-ai/get-started/manage-agora-account
  - https://docs.agora.io/en/conversational-ai/rest-api/restful-authentication
