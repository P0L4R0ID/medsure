export function resolveApiBaseUrl(configured, isDev) {
  const value = configured?.trim()
  return value ? value.replace(/\/+$/, '') : (isDev ? 'http://localhost:8000' : '')
}
