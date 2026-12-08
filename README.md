<a href="https://livekit.io/">
  <img src="./.github/assets/livekit-mark.png" alt="LiveKit logo" width="100" height="100">
</a>

# LiveKit Agents starter for Python

A starter project for building voice AI apps with [LiveKit Agents for Python](https://github.com/livekit/agents) and [LiveKit Cloud](https://cloud.livekit.io/).

## Getting started

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/), which manages Python and the project's dependencies.

1. Install the [LiveKit CLI](https://docs.livekit.io/intro/basics/cli/) and sign in to LiveKit Cloud:

   - **macOS:** `brew install livekit-cli`
   - **Linux:** `curl -sSL https://get.livekit.io/cli | bash`
   - **Windows:** `winget install LiveKit.LiveKitCLI`

   Sign up for a free [LiveKit Cloud](https://cloud.livekit.io/) account if you don't have one, then link it to the CLI:

   ```console
   lk cloud auth
   ```

1. Create your project from this starter:

   ```console
   lk agent init my-agent --template agent-starter-python
   ```

1. Talk to your agent. Run it in your terminal and speak into your microphone:

   ```console
   cd my-agent
   lk agent console
   ```

   If you didn't let `lk agent init` install dependencies, run `uv sync` first.

## What's included

The starter includes:

- A simple [voice AI assistant](https://docs.livekit.io/agents/start/voice-ai/) to extend and customize.
- A voice pipeline built on [LiveKit Inference](https://docs.livekit.io/agents/models/inference/), which gives you access to [models](https://docs.livekit.io/agents/models/) from top labs with no extra configuration:
  - The default LLM is Gemma 4 31B, an open-weight model [hosted by LiveKit](https://docs.livekit.io/agents/models/llm/livekit/) and tuned for voice AI.
  - The default TTS is [Fish Audio S2.1 Pro](https://docs.livekit.io/agents/models/tts/fishaudio/), an expressive and cost-effective voice.
  - More than 50 other models are available from OpenAI, Cartesia, Deepgram, and other providers.
  - [Realtime models](https://docs.livekit.io/agents/models/realtime/) such as OpenAI GPT-Live. Many other models are available through the [plugin ecosystem](https://docs.livekit.io/agents/models/#plugins).
- [Expressive mode](https://docs.livekit.io/agents/models/tts/expressive/), on by default, so your agent's voice carries emotion and pacing that fit the conversation.
- [Keyterms](https://docs.livekit.io/agents/models/stt/keyterms/), on by default, so speech recognition gets your names, brands, and jargon right, including names it picks up during the conversation, like a caller's.
- [LiveKit Turn Detector](https://docs.livekit.io/agents/logic/turns/turn-detector/), which knows when the user has finished speaking, in 14 languages.
- [Adaptive interruption handling](https://docs.livekit.io/agents/logic/turns/adaptive-interruption-handling/), which tells a real interruption from an "uh-huh" or background noise, so your agent doesn't stop talking when it shouldn't.
- [Background voice cancellation](https://docs.livekit.io/transport/media/noise-cancellation/).
- Session transcripts, traces, and recordings from LiveKit [Agent Observability](https://docs.livekit.io/testing/observability/).
- [Simulations](https://docs.livekit.io/testing/simulations/) that test full conversations with your agent, run in CI on every merge to `main`.
- A `Dockerfile` for [deploying to LiveKit Cloud](https://docs.livekit.io/deploy/agents/).

The starter works with any [custom web or mobile frontend](https://docs.livekit.io/frontends/) or with [telephony](https://docs.livekit.io/telephony/).

## Browser control

Kall can drive a real Chromium browser through two separate toolsets:

- **Native tools** (`src/browser_toolset.py`): a small, fast set tuned for voice —
  `browser_open`, `browser_describe_page`, `browser_find`, `browser_click`,
  `browser_type`, `browser_screenshot`, and `browser_close`.
- **Playwright MCP specialist** (`src/browser_mcp.py`): the long tail (tabs, network,
  console, dialogs, uploads, PDFs, and more) from Microsoft's official
  [`@playwright/mcp`](https://github.com/microsoft/playwright-mcp). Kall hands off to
  it with `use_full_browser_control`, and it hands back with `finish_browser_task`.

Install the browser locally after `uv sync`:

```console
uv run playwright install chromium
```

### Seeing the browser

The browser runs on whichever machine runs the agent:

- **Locally** (`lk agent console`, or `lk agent dev --deployment production`), Kall
  opens a real, visible Chromium window you can watch it drive. On Windows and
  macOS this is the default; set `BROWSER_HEADLESS=false` in `.env.local` to force
  it.
- **Deployed to LiveKit Cloud or running in Docker**, the browser is headless on
  the server, so there is no window on your machine. Run the agent locally if you
  want to watch it work. If no window appears, the agent is almost certainly
  running on a remote host.

The visible window uses a dedicated, isolated profile with its own cookies, not
your everyday Chrome profile, so it is not signed in to your accounts. On Linux a
display (`DISPLAY` or Wayland) is required.

Browser behavior is configured with environment variables (see `.env.example`):
`BROWSER_HEADLESS`, `BROWSER_NO_SANDBOX`, `BROWSER_TIMEOUT_MS`,
`BROWSER_NAV_TIMEOUT_MS`, `BROWSER_MAX_ELEMENTS`, `BROWSER_ALLOWED_ORIGINS`,
`BROWSER_BLOCKED_ORIGINS`, `BROWSER_OUTPUT_DIR`, and `BROWSER_ALLOW_CODE`.

`browser_run_code_unsafe` is always hidden. `browser_evaluate` is hidden unless
`BROWSER_ALLOW_CODE=true`, so arbitrary code execution stays opt-in. Screenshots
are saved to a **"Kall Screenshots" folder on your Desktop** when the agent runs
on your PC (falling back to `output/browser` elsewhere); override with
`BROWSER_OUTPUT_DIR`.

Screenshots land on the machine running the agent. If you talk to a deployed
Cloud agent from your phone, the file is on the server, not your phone — a
frontend app is needed to push the image to the device.

## Run the agent

The `lk agent console`, `lk agent dev`, and `lk agent debugger` commands run your agent on your own machine. To talk to it in your terminal:

```console
lk agent console
```

To connect it to LiveKit Cloud so a frontend, a phone call, or the [Agent Console](https://docs.livekit.io/testing/agent-console/) can reach it:

```console
lk agent dev --deployment production
```

`lk agent dev` registers under a random `dev-xxxx` deployment by default, which isolates it from normal traffic. The web frontend dispatches by agent name only, so it will not reach a dev-isolated worker and reports "Agent did not join the room". `--deployment production` makes the local worker serve that traffic. You can set `LIVEKIT_AGENT_DEPLOYMENT=production` in `.env.local` instead of passing the flag every time.

To let a coding agent or a script test it one text turn at a time, use the [agent debugger](https://docs.livekit.io/testing/debugger/). Each turn prints the agent's reply along with the tool calls and handoffs behind it:

```console
lk agent debugger start
lk agent debugger say "Hi, what can you do?"
lk agent debugger stop
```

In production, run the agent directly:

```console
uv run src/agent.py start
```

## Web frontend

This project ships the [React starter](https://github.com/livekit-examples/agent-starter-react) in `frontend/`. It connects to the `kall` agent using the same `.env.local` credentials and dispatches the agent explicitly by name.

On Windows, start the agent and the frontend together:

```console
.\dev.cmd
```

Or run them in two terminals:

```console
# Terminal 1: the agent. It must stay running for the whole conversation.
lk agent dev --deployment production
```

```console
# Terminal 2: the frontend.
cd frontend
pnpm dev
```

Then open <http://localhost:3000> and click **Start call**. Wait for the agent's greeting before speaking; the first greeting can take several seconds while the models warm up.

### If the session closes or Kall does not answer

- **The agent is probably not running.** There is no deployed agent by default, so the local worker must stay running in its own terminal. Look for `registered worker {"agent_name": "kall", "deployment": "", ...}`. Without a job assignment, the frontend waits 20 seconds and reports "Agent did not join the room". Use `lk agent dev --deployment production`, not plain `lk agent dev` (which isolates traffic under a random `dev-xxxx` deployment) and not `lk agent console` (which runs a private terminal room and does not register an agent for the web frontend).
- **Allow the microphone.** Denying it makes the call fail immediately. Re-allow it in the browser's site settings, then reload.
- **Click Start Audio if you see it.** Browsers block autoplay, so the greeting may be silent until you press that button.
- **Test on a phone over HTTPS.** Browsers only grant microphone access on secure origins. `http://<pc-ip>:3000` is not secure, so the microphone is blocked and the call fails. Test on the PC at `http://localhost:3000`, or expose the frontend through an HTTPS tunnel (for example Cloudflare Tunnel or ngrok).

## Frontends and telephony

Pair the agent with a prebuilt frontend starter, or add telephony:

| Platform | Link | Description |
|----------|----------|-------------|
| **Web** | [`livekit-examples/agent-starter-react`](https://github.com/livekit-examples/agent-starter-react) | Web voice AI assistant with React & Next.js |
| **iOS/macOS** | [`livekit-examples/agent-starter-swift`](https://github.com/livekit-examples/agent-starter-swift) | Native iOS, macOS, and visionOS voice AI assistant |
| **Flutter** | [`livekit-examples/agent-starter-flutter`](https://github.com/livekit-examples/agent-starter-flutter) | Cross-platform voice AI assistant app |
| **React Native** | [`livekit-examples/voice-assistant-react-native`](https://github.com/livekit-examples/voice-assistant-react-native) | Native mobile app with React Native & Expo |
| **Android** | [`livekit-examples/agent-starter-android`](https://github.com/livekit-examples/agent-starter-android) | Native Android app with Kotlin & Jetpack Compose |
| **Web Embed** | [`livekit-examples/agent-starter-embed`](https://github.com/livekit-examples/agent-starter-embed) | Voice AI widget for any website |
| **Telephony** | [Documentation](https://docs.livekit.io/telephony/) | Add inbound or outbound calling to your agent |

For more options, see the [frontend guide](https://docs.livekit.io/frontends/).

## Testing and debugging

Simulations run full multi-turn conversations between a simulated user and your agent on LiveKit Cloud, then judge each transcript. The scenarios live in [`scenarios.yaml`](scenarios.yaml). Run them locally with the CLI:

```console
lk agent simulate text --scenarios scenarios.yaml
```

The `Simulations` workflow in [`.github/workflows/simulations.yml`](.github/workflows/simulations.yml) runs the same file on every merge to `main`, and on demand from the Actions tab. It doesn't run on every pull request push because each run uses real inference. See the [simulations guide](https://docs.livekit.io/testing/simulations/) for how to write scenarios and read results.

To check a change turn by turn without a live session, use the [agent debugger](https://docs.livekit.io/testing/debugger/) shown in [Run the agent](#run-the-agent).

To debug a running agent, open it in the [Agent Console](https://docs.livekit.io/testing/agent-console/). It shows events, tool calls, and model timing as you talk to the agent. To stream logs from a deployed agent, run `lk agent logs`.

## Using coding agents

This project works with coding agents like [Claude Code](https://claude.com/product/claude-code), [Cursor](https://www.cursor.com/), and [Codex](https://openai.com/codex/).

**Agent skills.** Install LiveKit's [agent skills](https://docs.livekit.io/reference/developer-tools/agent-skills/), which teach your coding agent to build, debug, test, and deploy LiveKit agents:

```console
lk skills install
```

To get the latest skills, run `lk skills update`.

**`AGENTS.md`.** Teaches your coding agent LiveKit's best practices for workflows, handoffs, and testing, and has it check its changes with the [agent debugger](https://docs.livekit.io/testing/debugger/).

For more, see the [coding agents guide](https://docs.livekit.io/intro/coding-agents/).

## Using this template for your own project

After you create your own project from this template:

- **Commit `uv.lock`.** The template doesn't track it, but your project should, for reproducible builds. If you deploy to LiveKit Cloud, commit `livekit.toml` too.
- **Commit the agent skills** and `skills-lock.json`, if you installed them in the project.
- **Add repository secrets.** Add `LIVEKIT_URL`, `LIVEKIT_API_KEY`, and `LIVEKIT_API_SECRET` as [repository secrets](https://docs.github.com/en/actions/how-tos/writing-workflows/choosing-what-your-workflow-does/using-secrets-in-github-actions) so the simulations can run in CI.

## Deploying to production

To deploy the agent to LiveKit Cloud, see the [deployment guide](https://docs.livekit.io/deploy/agents/).

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.
