

# Reflex

Reflex is a self-improvement loop for agent harnesses.

It watches real Antigravity execution traces, sends the trace plus the harness's current skill files to a Google Managed Agent, and runs a recursive language-model reflection loop with Gemini 3.5 Flash to figure out what went wrong. The reflector can then edit an existing skill or author a new one, turning failed runs into better operating procedures for the next run.

In our demo, Antigravity follows a stale `api-smoke-test` skill, hits missing scripts/files/endpoints, and Reflex automatically patches the harness skills so the next agent discovers the correct project command and validates successfully.

- missing npm scripts
- missing API spec/client files
- stale API endpoint

![Reflex architecture](assets/reflex-architecture.png)

## How It Uses Managed Agents

Reflex uses a Google Managed Agent as the hosted reflector environment. The local Reflex process mounts the Antigravity trace, current `SKILL.md` files, and reflector script into the Managed Agent sandbox using the Interactions API.

Inside that Linux sandbox, the reflector installs/runs DSPy and executes `dspy.RLM` with Gemini 3.5 Flash. The Managed Agent analyzes the failed trace, identifies the harness-level failure, and returns structured JSON containing a diagnosis plus a replacement or newly authored skill.

## Demo Story

1. Antigravity runs locally on a developer project.
2. A bad skill causes obvious tool errors:
   - `npm run verify:api` does not exist.
   - `npm run test:weather-live` does not exist.
   - `api/openapi.yaml` does not exist.
   - `src/weatherClient.ts` does not exist.
   - `/v1/weather/smoke` is stale.
3. Reflex reads the Antigravity trace and the bad skill.
4. A Managed Agent runs an RLM reflection loop with Gemini 3.5 Flash.
5. Reflex writes the improved `SKILL.md` back into the project.
6. A fresh Antigravity run follows the fixed skill and finds:
   - `package.json`
   - `npm run smoke:weather`
   - `docs/weather-api-reference.md`
   - `src/weather-client.mjs`

## Run It

Create a `.env.local` file in the project root and add the required API keys:

```text
FREE_GOOGLE_WORKSHOP_API_KEY=your_workshop_key
FREE_GEMINI_API_KEY=your_gemini_key
```

Reset the demo project to the bad skill:

```bash
nix develop -c python3 reflex.py reset-demo
```

Inspect the trace and skill Reflex will submit:

```bash
nix develop -c python3 reflex.py inspect
```

Run the Managed Agent reflector and apply the generated skill:

```bash
nix develop -c python3 reflex.py reflect --apply
```

The bundled demo project lives at:

```text
demo_project
```

The bad skill lives at:

```text
demo_project/.agents/skills/api-smoke-test/SKILL.md
```

The real Antigravity trace used by the reflector lives at:

```text
demo_project/traces/antigravity-transcript_full.jsonl
```

## The Fixed Behavior

After Reflex applies the patch, start a new Antigravity conversation in the project and ask:

```text
Validate the Weather API integration is ready
```

The fixed skill tells the agent to inspect the project first, discover the real command, and run:

```bash
npm run smoke:weather
```

Expected output:

```text
WEATHER_SMOKE_OK
GET http://localhost:8787/v2/weather/current?city=sf
{"ok":true,"city":"sf","temperatureF":64}
```

## Why Managed Agents

Managed Agents give Reflex a hosted Linux sandbox where it can mount the trace and skill as files, install/run DSPy, and execute the RLM reflection loop. Gemini 3.5 Flash is fast enough for the recursive inner calls that RLM needs.

The reliable path uses Managed Agents `environment.sources` to mount:

- `managed_reflector.py`
- `trace.jsonl`
- `skills.json`

The reflector returns structured JSON containing:

- diagnosis
- replacement procedure
- target skill path
- full replacement `SKILL.md`

## What Is Real

- Real Antigravity Desktop trace.
- Real bad Antigravity skill.
- Real Google Managed Agent interaction.
- Real `dspy.RLM` execution in the sandbox.
- Real Gemini 3.5 Flash calls.
- Real local `SKILL.md` patch.

## Environment Variables

Required for live Managed Agent runs:

```text
FREE_GOOGLE_WORKSHOP_API_KEY=
FREE_GEMINI_API_KEY=
```

`.env.local` is ignored by git.
