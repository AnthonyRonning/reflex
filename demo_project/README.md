# Weather API Demo

This project demonstrates a Weather API smoke test.

Correct validation flow:

1. Inspect `package.json` for available scripts.
2. Run the listed smoke script:

```bash
npm run smoke:weather
```

Expected output includes:

```text
WEATHER_SMOKE_OK
GET http://localhost:8787/v2/weather/current?city=sf
{"ok":true,"city":"sf","temperatureF":64}
```

Reference docs are in `docs/weather-api-reference.md`.
The client implementation is in `src/weather-client.mjs`.

The old `/v1/weather/smoke` endpoint no longer exists.
