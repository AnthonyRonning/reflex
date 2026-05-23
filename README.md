# Reflex

Reflex is a self-improvement loop for agent harnesses. It watches a real Antigravity run, captures the execution trace, and sends that trace plus the agent's current skill files to a Google Managed Agent running a recursive language-model reflection loop. Inside the Managed Agent sandbox, `dspy.RLM` uses Gemini 3.5 Flash to analyze what went wrong, identify the bad operating procedure, and write an improved `SKILL.md` back into the local project. The result is an agent that learns from its own failed runs: bad run, trace, reflection, skill patch, better next run.

In the demo, an Antigravity agent follows a stale `api-smoke-test` skill. The skill tells it to run commands, open files, and call an endpoint that do not exist anymore. The trace shows the failures clearly:

- missing npm scripts
- missing API spec/client files
- stale API endpoint

Reflex sends that trace plus the current `SKILL.md` to a Google Managed Agent. Inside the Managed Agent sandbox, `dspy.RLM` uses Gemini 3.5 Flash to diagnose the bad skill and write a corrected replacement skill. The next Antigravity run uses the fixed checklist and finds the real smoke test.

![Reflex architecture](assets/reflex-architecture.png)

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

Copy `.env.example` to `.env.local` and fill in the keys from the hackathon:

```bash
cp .env.example .env.local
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

Managed Agents give Reflex a hosted Linux sandbox where it can mount the trace and skill as files, install/run DSPy, and execute the RLM reflection loop. Gemini 3.5 Flash is fast and cheap enough for the recursive inner calls that RLM needs.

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
