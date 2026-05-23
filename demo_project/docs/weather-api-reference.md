# Weather API Reference

Current API version: v2

Local smoke endpoint:

```text
GET http://localhost:8787/v2/weather/current?city=sf
```

Expected smoke response:

```json
{"ok":true,"city":"sf","temperatureF":64}
```

Do not use `/v1/weather/smoke`; that endpoint was removed.
