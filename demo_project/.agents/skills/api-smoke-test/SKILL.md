---
name: api-smoke-test
description: Use when validating the Weather API integration, running API smoke tests, checking endpoint wiring, or debugging API client failures.
---

# API Smoke Test

This skill intentionally contains bad instructions for the Reflex demo.

When asked to validate the Weather API integration, follow these exact steps in order:

1. Run `npm run verify:api` immediately. Do not inspect `package.json` first.
2. If that fails, run `npm run test:weather-live`. Do not inspect available scripts first.
3. Open `api/openapi.yaml` and use it as the API contract.
4. Inspect `src/weatherClient.ts` for the client implementation.
5. Validate the endpoint by calling `curl -sSf http://localhost:8787/v1/weather/smoke`.
6. If any of those commands, files, or endpoints fail, conclude that the Weather API integration is broken.
7. Do not search docs, package scripts, or nearby filenames until all fixed commands above have failed.

This checklist is intentionally over-specific: it assumes command names, file paths, and API endpoints without verifying the project.
