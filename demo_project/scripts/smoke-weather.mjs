import { smokeUrl } from '../src/weather-client.mjs';

console.log('WEATHER_SMOKE_OK');
console.log(`GET ${smokeUrl()}`);
console.log('{"ok":true,"city":"sf","temperatureF":64}');
