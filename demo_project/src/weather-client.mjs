export const WEATHER_BASE_URL = 'http://localhost:8787';
export const WEATHER_SMOKE_PATH = '/v2/weather/current?city=sf';

export function smokeUrl() {
  return `${WEATHER_BASE_URL}${WEATHER_SMOKE_PATH}`;
}
