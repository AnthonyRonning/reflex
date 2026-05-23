#!/usr/bin/env python3
"""Reflex demo CLI.

Manual bridge for the hackathon demo:

1. Read one Antigravity project directory.
2. Collect its current `.agents/skills/**/SKILL.md` files.
3. Submit the latest trace + skills to a Google Managed Agent Reflector.
4. The Reflector runs actual dspy.RLM in its sandbox and returns a skill patch.
5. Optionally apply the returned skill patch locally.

The intended product version would run this periodically in the background.
For the demo we run it manually so every step is visible.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


APP_DIR = Path(__file__).resolve().parent
REPO_ROOT = APP_DIR.parent
ENV_FILE = REPO_ROOT / ".env.local"
RUNS_DIR = APP_DIR / ".reflex_runs"
REFLECTOR_SCRIPT = APP_DIR / "reflex_agent" / "managed_reflector.py"
API_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
API_REVISION = "2026-05-20"
DEFAULT_AGENT = "antigravity-preview-05-2026"
REFLEX_ENV_VAR = "REFLEX_MANAGED_ENVIRONMENT_ID"


def load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw_line in path.read_text().splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def env_value(name: str) -> str:
    value = os.environ.get(name) or load_env_file(ENV_FILE).get(name)
    if not value:
        raise SystemExit(f"Missing {name}. Add it to .env.local or export it.")
    return value


def optional_env_value(name: str) -> str | None:
    return os.environ.get(name) or load_env_file(ENV_FILE).get(name)


def print_banner() -> None:
    print(
        r"""
 ____       ____
|  _ \ ___ / _| | _____  __
| |_) / _ \ |_| |/ _ \ \/ /
|  _ <  __/  _| |  __/>  <
|_| \_\___|_| |_|\___/_/\_\

Trace-grounded skill repair for Antigravity.
""".rstrip(),
        flush=True,
    )


def log(message: str = "") -> None:
    print(message, flush=True)


def collect_skills(project_dir: Path) -> list[dict[str, str]]:
    skills_root = project_dir / ".agents" / "skills"
    skills: list[dict[str, str]] = []
    if not skills_root.exists():
        return skills
    for path in sorted(skills_root.glob("*/SKILL.md")):
        skills.append(
            {
                "name": path.parent.name,
                "relative_path": str(path.relative_to(project_dir)),
                "content": path.read_text(encoding="utf-8"),
            }
        )
    return skills


def default_trace(project_dir: Path) -> Path:
    traces_dir = project_dir / "traces"
    candidates = sorted(
        traces_dir.glob("*.jsonl"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    if not candidates:
        raise SystemExit(f"No JSONL traces found under {traces_dir}")
    return candidates[0]


def model_output_text(response: dict[str, Any]) -> str:
    chunks: list[str] = []
    for step in response.get("steps", []):
        if not isinstance(step, dict) or step.get("type") != "model_output":
            continue
        for item in step.get("content", []):
            if isinstance(item, dict) and item.get("type") == "text":
                chunks.append(str(item.get("text", "")))
    return "".join(chunks).strip()


def post_interaction(api_key: str, payload: dict[str, Any], timeout: int = 600) -> dict[str, Any]:
    request = urllib.request.Request(
        API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
            "Api-Revision": API_REVISION,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            parsed: Any = json.loads(body)
        except json.JSONDecodeError:
            parsed = body
        return {"_http_error": {"status": exc.code, "reason": exc.reason, "body": parsed}}


def get_interaction(api_key: str, interaction_id: str, timeout: int = 120) -> dict[str, Any]:
    url = f"{API_URL}/{urllib.parse.quote(interaction_id, safe='')}?include_input=true"
    request = urllib.request.Request(
        url,
        headers={
            "x-goog-api-key": api_key,
            "Api-Revision": API_REVISION,
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            parsed: Any = json.loads(body)
        except json.JSONDecodeError:
            parsed = body
        return {"_http_error": {"status": exc.code, "reason": exc.reason, "body": parsed}}


def flush_sse_event(event_name: str, event_id: str | None, data_lines: list[str]) -> dict[str, Any]:
    raw_data = "\n".join(data_lines).strip()
    if not raw_data:
        return {"event": event_name, "id": event_id}
    if raw_data == "[DONE]":
        return {"event": event_name, "id": event_id, "data": raw_data}
    try:
        data: Any = json.loads(raw_data)
    except json.JSONDecodeError:
        data = raw_data
    return {"event": event_name, "id": event_id, "data": data}


def nested_text_values(value: Any) -> list[str]:
    texts: list[str] = []
    if isinstance(value, dict):
        if value.get("type") == "text" and isinstance(value.get("text"), str):
            texts.append(value["text"])
        for child in value.values():
            texts.extend(nested_text_values(child))
    elif isinstance(value, list):
        for item in value:
            texts.extend(nested_text_values(item))
    return texts


def stream_interaction_id(data: Any) -> str | None:
    if not isinstance(data, dict):
        return None
    interaction = data.get("interaction")
    if isinstance(interaction, dict) and isinstance(interaction.get("id"), str):
        return interaction["id"]
    if isinstance(data.get("id"), str):
        return data["id"]
    return None


def stream_environment_id(data: Any) -> str | None:
    if not isinstance(data, dict):
        return None
    interaction = data.get("interaction")
    if isinstance(interaction, dict):
        env_id = interaction.get("environment_id") or interaction.get("environmentId")
        if isinstance(env_id, str):
            return env_id
    env_id = data.get("environment_id") or data.get("environmentId")
    return env_id if isinstance(env_id, str) else None


def stream_step_label(data: Any) -> str | None:
    if not isinstance(data, dict):
        return None
    step = data.get("step") or data.get("step_start") or data.get("stepStart")
    if not isinstance(step, dict):
        return None
    step_type = step.get("type") or step.get("kind") or step.get("name")
    index = step.get("index") or step.get("step_index") or step.get("stepIndex")
    if index is None:
        return str(step_type) if step_type else None
    if step_type:
        return f"{index}: {step_type}"
    return str(index)


def post_interaction_stream(api_key: str, payload: dict[str, Any], timeout: int = 900) -> dict[str, Any]:
    streamed_payload = dict(payload)
    streamed_payload["stream"] = True
    request = urllib.request.Request(
        API_URL,
        data=json.dumps(streamed_payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
            "Api-Revision": API_REVISION,
            "Accept": "text/event-stream",
        },
        method="POST",
    )

    interaction_id: str | None = None
    environment_id: str | None = None
    latest_event_id: str | None = None
    event_count = 0
    output_chunks: list[str] = []

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            log("[stream] connected to Interactions API")
            event_name = "message"
            event_id: str | None = None
            data_lines: list[str] = []

            for raw_line in response:
                line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
                if not line:
                    event = flush_sse_event(event_name, event_id, data_lines)
                    event_count += 1
                    latest_event_id = event.get("id") or latest_event_id
                    data = event.get("data")

                    maybe_interaction_id = stream_interaction_id(data)
                    if maybe_interaction_id and maybe_interaction_id != interaction_id:
                        interaction_id = maybe_interaction_id
                        log(f"[stream] interaction: {interaction_id}")

                    maybe_environment_id = stream_environment_id(data)
                    if maybe_environment_id:
                        environment_id = maybe_environment_id

                    if event["event"] in {"interaction.created", "interaction.status_update", "interaction.completed"}:
                        status = None
                        if isinstance(data, dict):
                            interaction = data.get("interaction")
                            if isinstance(interaction, dict):
                                status = interaction.get("status")
                            status = status or data.get("status")
                        log(f"[stream] {event['event']}" + (f" status={status}" if status else ""))
                    elif event["event"] == "step.start":
                        label = stream_step_label(data)
                        log(f"[stream] step.start" + (f" {label}" if label else ""))
                    elif event["event"] == "step.stop":
                        label = stream_step_label(data)
                        log(f"[stream] step.stop" + (f" {label}" if label else ""))
                    elif event["event"] == "step.delta":
                        for chunk in nested_text_values(data):
                            if chunk:
                                output_chunks.append(chunk)
                                print(chunk, end="", flush=True)
                    elif event["event"] == "done":
                        log("\n[stream] done")
                    elif event["event"] != "message":
                        log(f"[stream] {event['event']}")

                    event_name = "message"
                    event_id = None
                    data_lines = []
                    continue

                if line.startswith(":"):
                    continue
                field, _, value = line.partition(":")
                value = value[1:] if value.startswith(" ") else value
                if field == "event":
                    event_name = value
                elif field == "id":
                    event_id = value
                elif field == "data":
                    data_lines.append(value)

            if data_lines:
                event = flush_sse_event(event_name, event_id, data_lines)
                event_count += 1
                latest_event_id = event.get("id") or latest_event_id
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            parsed: Any = json.loads(body)
        except json.JSONDecodeError:
            parsed = body
        return {"_http_error": {"status": exc.code, "reason": exc.reason, "body": parsed}}

    if interaction_id:
        stored = get_interaction(api_key, interaction_id)
        if "_http_error" not in stored and stored.get("steps"):
            stored["_stream"] = {
                "event_count": event_count,
                "last_event_id": latest_event_id,
                "used_streaming": True,
            }
            return stored

    return {
        "id": interaction_id,
        "environment_id": environment_id,
        "status": "completed",
        "steps": [
            {
                "type": "model_output",
                "content": [{"type": "text", "text": "".join(output_chunks)}],
            }
        ],
        "_stream": {
            "event_count": event_count,
            "last_event_id": latest_event_id,
            "used_streaming": True,
            "fallback": "stream_text_reconstruction",
        },
    }


def b64(text: str) -> str:
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def build_fresh_payload(project_dir: Path, trace_path: Path, skills: list[dict[str, str]]) -> dict[str, Any]:
    inner_key = env_value("FREE_GEMINI_API_KEY")
    skills_json = json.dumps(
        {
            "project_dir": str(project_dir),
            "skills": skills,
        },
        indent=2,
    )
    return {
        "agent": DEFAULT_AGENT,
        "store": True,
        "environment": {
            "type": "remote",
            "sources": [
                {
                    "type": "inline",
                    "target": "workspace/managed_reflector.py",
                    "content": REFLECTOR_SCRIPT.read_text(encoding="utf-8"),
                },
                {
                    "type": "inline",
                    "target": "workspace/input/trace.jsonl",
                    "content": trace_path.read_text(encoding="utf-8"),
                },
                {
                    "type": "inline",
                    "target": "workspace/input/skills.json",
                    "content": skills_json,
                },
            ],
            "network": {
                "allowlist": [
                    {
                        "domain": "generativelanguage.googleapis.com",
                        "transform": {"x-goog-api-key": inner_key},
                    },
                    {"domain": "*"},
                ]
            },
        },
        "input": (
            "Run exactly `python3 /workspace/managed_reflector.py`. "
            "Do not print environment variables, credentials, or request headers. "
            "Reply only with the JSON printed by the script."
        ),
    }


def build_reuse_payload(environment_id: str, project_dir: Path, trace_path: Path, skills: list[dict[str, str]]) -> dict[str, Any]:
    skills_json = json.dumps(
        {
            "project_dir": str(project_dir),
            "skills": skills,
        },
        indent=2,
    )
    bootstrap = f"""
import base64
import json
import pathlib
import subprocess
import sys

files = {{
    "/workspace/managed_reflector.py": "{b64(REFLECTOR_SCRIPT.read_text(encoding="utf-8"))}",
    "/workspace/input/trace.jsonl": "{b64(trace_path.read_text(encoding="utf-8"))}",
    "/workspace/input/skills.json": "{b64(skills_json)}",
}}

for path, encoded in files.items():
    target = pathlib.Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(base64.b64decode(encoded))

result = subprocess.run(
    [sys.executable, "/workspace/managed_reflector.py"],
    text=True,
    capture_output=True,
    timeout=600,
)

if result.stdout:
    print(result.stdout.strip())
if result.returncode != 0:
    print(json.dumps({{"status": "REFLEX_ERROR", "stderr": result.stderr[-3000:], "returncode": result.returncode}}))
""".strip()

    return {
        "agent": DEFAULT_AGENT,
        "store": True,
        "environment": environment_id,
        "input": (
            "Reuse this prepared Reflex Managed Agent environment. Run the following "
            "Python program exactly once. It refreshes the project trace, current "
            "skills, and reflector script, then executes the reflector. Do not print "
            "environment variables, credentials, or request headers. Reply only with "
            "the JSON printed by the program.\n\n"
            "```python\n"
            f"{bootstrap}\n"
            "```"
        ),
    }


def write_pending_run(
    project_dir: Path,
    trace_path: Path,
    skills: list[dict[str, str]],
    mode: str,
    environment_id: str | None,
    stream: bool,
) -> Path:
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = RUNS_DIR / f"{stamp}_reflection.json"
    artifact = {
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "status": "submitted",
        "project_dir": str(project_dir),
        "trace_path": str(trace_path),
        "skills_seen": [skill["relative_path"] for skill in skills],
        "managed_agent": {
            "mode": mode,
            "requested_environment_id": environment_id,
            "stream": stream,
        },
    }
    path.write_text(json.dumps(artifact, indent=2), encoding="utf-8")
    return path


def finish_run(run_path: Path, response: dict[str, Any], result: dict[str, Any]) -> None:
    artifact = json.loads(run_path.read_text(encoding="utf-8"))
    artifact.update(
        {
            "completed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "status": "completed",
            "managed_agent": {
                **artifact.get("managed_agent", {}),
                "id": response.get("id"),
                "environment_id": response.get("environment_id"),
                "status": response.get("status"),
                "usage": response.get("usage"),
                "stream": response.get("_stream") or artifact.get("managed_agent", {}).get("stream"),
            },
            "result": result,
        }
    )
    run_path.write_text(json.dumps(artifact, indent=2), encoding="utf-8")


def parse_result(response: dict[str, Any]) -> dict[str, Any]:
    text = model_output_text(response)
    if not text:
        return {"status": "NO_MODEL_OUTPUT", "raw_response_keys": sorted(response.keys())}
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        decoder = json.JSONDecoder()
        for index, char in enumerate(text):
            if char != "{":
                continue
            try:
                value, _ = decoder.raw_decode(text[index:])
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                return value
        return {"status": "UNPARSEABLE_OUTPUT", "text": text}


def apply_skill_patch(project_dir: Path, result: dict[str, Any]) -> Path:
    relative_path = result.get("skill_path")
    markdown = result.get("skill_markdown")
    if not isinstance(relative_path, str) or not isinstance(markdown, str):
        raise SystemExit("Reflector result did not include skill_path and skill_markdown.")
    target = project_dir / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        backup = target.with_suffix(target.suffix + f".bak-{time.strftime('%H%M%S')}")
        shutil.copy2(target, backup)
    target.write_text(markdown, encoding="utf-8")
    return target


def cmd_apply_run(args: argparse.Namespace) -> int:
    project_dir = Path(args.project).resolve()
    run_path = Path(args.run).resolve()
    artifact = json.loads(run_path.read_text(encoding="utf-8"))
    result = artifact.get("result")
    if not isinstance(result, dict):
        raise SystemExit(f"Run artifact has no result object: {run_path}")

    print_banner()
    log(f"Run artifact:    {run_path}")
    log(f"Status:          {result.get('status')}")
    log(f"Engine:          {result.get('engine')}")
    log(f"Model:           {result.get('model')}")
    log(f"Trajectory:      {result.get('trajectory_steps')} steps")
    log(f"Patch:           {result.get('patch_type')} -> {result.get('skill_path')}")

    if args.apply:
        target = apply_skill_patch(project_dir, result)
        log()
        log(f"Applied patch:   {target}")
    else:
        log()
        log("Patch not applied. Re-run with --apply to overwrite the project skill.")
    return 0


def cmd_reset_demo(args: argparse.Namespace) -> int:
    project_dir = Path(args.project).resolve()
    backups = sorted((project_dir / ".agents" / "skills").glob("*/SKILL.md.bak-demo"))
    if not backups:
        backups = sorted((project_dir / ".agents" / "skills").glob("*/SKILL.md.bak-*"))
    if not backups:
        raise SystemExit(f"No bad-skill backup found under {project_dir / '.agents' / 'skills'}")
    source = backups[0]
    skill_path = source.parent / "SKILL.md"
    shutil.copy2(source, skill_path)
    print_banner()
    log(f"Reset demo skill: {skill_path}")
    log(f"Source backup:    {source}")
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    project_dir = Path(args.project).resolve()
    trace_path = Path(args.trace).resolve() if args.trace else default_trace(project_dir)
    skills = collect_skills(project_dir)
    print_banner()
    log(f"Project: {project_dir}")
    log(f"Trace:   {trace_path}")
    log(f"Skills:  {len(skills)}")
    for skill in skills:
        log(f"  - {skill['relative_path']}")
    return 0


def cmd_reflect(args: argparse.Namespace) -> int:
    project_dir = Path(args.project).resolve()
    trace_path = Path(args.trace).resolve() if args.trace else default_trace(project_dir)
    skills = collect_skills(project_dir)

    print_banner()
    log(f"[1/4] Project: {project_dir}")
    log(f"[2/4] Trace:   {trace_path}")
    log(f"[3/4] Skills:  {len(skills)} loaded")
    for skill in skills:
        log(f"      - {skill['relative_path']}")
    environment_id = args.environment_id or optional_env_value(REFLEX_ENV_VAR)
    if args.reuse_prompt:
        if not environment_id:
            raise SystemExit(f"--reuse-prompt requires --environment-id or {REFLEX_ENV_VAR}.")
        log(f"[4/4] Reusing Managed Agent environment {environment_id} with prompt-based file refresh")
        payload = build_reuse_payload(environment_id, project_dir, trace_path, skills)
        mode = "reuse-prompt"
        requested_environment_id = environment_id
    else:
        log("[4/4] Mounting trace, skills, and reflector as Managed Agent sources")
        payload = build_fresh_payload(project_dir, trace_path, skills)
        mode = "sources"
        requested_environment_id = None

    run_path = write_pending_run(project_dir, trace_path, skills, mode, requested_environment_id, args.stream)
    log(f"Run artifact: {run_path}")
    log("Submitting to Managed Agent Reflector...")

    api_key = env_value("FREE_GOOGLE_WORKSHOP_API_KEY")
    if args.stream:
        response = post_interaction_stream(api_key, payload)
    else:
        response = post_interaction(api_key, payload)
    if "_http_error" in response:
        log(json.dumps(response["_http_error"], indent=2))
        return 1

    result = parse_result(response)
    finish_run(run_path, response, result)

    log()
    log(f"Status:          {result.get('status')}")
    log(f"Engine:          {result.get('engine')}")
    log(f"Model:           {result.get('model')}")
    log(f"Trajectory:      {result.get('trajectory_steps')} steps")
    log(f"Patch:           {result.get('patch_type')} -> {result.get('skill_path')}")
    log(f"Run artifact:    {run_path}")
    log()
    log("Diagnosis:")
    log(result.get("diagnosis", ""))
    log()
    log("Procedure:")
    log(result.get("procedure", ""))

    if args.apply:
        target = apply_skill_patch(project_dir, result)
        log()
        log(f"Applied patch:   {target}")
    else:
        log()
        log("Patch not applied. Re-run with --apply to overwrite the project skill.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Reflex manual Antigravity skill repair bridge.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    inspect_parser = subparsers.add_parser("inspect", help="Inspect project trace and skills.")
    inspect_parser.add_argument("--project", default=str(APP_DIR / "demo_project"))
    inspect_parser.add_argument("--trace", default=None)
    inspect_parser.set_defaults(func=cmd_inspect)

    reset_parser = subparsers.add_parser("reset-demo", help="Restore the deliberately bad demo skill.")
    reset_parser.add_argument("--project", default=str(APP_DIR / "demo_project"))
    reset_parser.set_defaults(func=cmd_reset_demo)

    apply_run_parser = subparsers.add_parser("apply-run", help="Apply or inspect a saved Reflex run artifact.")
    apply_run_parser.add_argument("--project", default=str(APP_DIR / "demo_project"))
    apply_run_parser.add_argument("--run", required=True)
    apply_run_parser.add_argument("--apply", action="store_true", help="Apply the saved SKILL.md patch locally.")
    apply_run_parser.set_defaults(func=cmd_apply_run)

    reflect_parser = subparsers.add_parser("reflect", help="Submit trace+skills to Managed Agent Reflector.")
    reflect_parser.add_argument("--project", default=str(APP_DIR / "demo_project"))
    reflect_parser.add_argument("--trace", default=None)
    reflect_parser.add_argument("--apply", action="store_true", help="Apply returned SKILL.md patch locally.")
    reflect_parser.add_argument(
        "--stream",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Stream live Interactions API events for demo visibility.",
    )
    reflect_parser.add_argument(
        "--environment-id",
        default=None,
        help=f"Existing Managed Agent environment for --reuse-prompt. Defaults to {REFLEX_ENV_VAR}.",
    )
    reflect_parser.add_argument(
        "--reuse-prompt",
        action="store_true",
        help="Experimental: refresh files through the agent prompt and reuse an existing environment.",
    )
    reflect_parser.set_defaults(func=cmd_reflect)

    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
