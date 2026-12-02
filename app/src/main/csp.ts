/**
 * Content-Security-Policy for the renderer. Set as a response header (not a <meta> tag):
 * `frame-ancestors` is ignored in meta tags. The daemon port is random, hence the loopback
 * port wildcard in `connect-src`.
 */
export function buildCsp(opts: { dev: boolean; meta?: boolean }): string {
  const connect = [
    "'self'",
    'http://127.0.0.1:*',
    ...(opts.dev ? ['ws://localhost:*', 'http://localhost:*'] : [])
  ]
  const directives: Record<string, string[]> = {
    'default-src': ["'none'"],
    'script-src': opts.dev ? ["'self'", "'unsafe-inline'"] : ["'self'"],
    'style-src': opts.dev ? ["'self'", "'unsafe-inline'"] : ["'self'"],
    'font-src': ["'self'"],
    'img-src': ["'self'", 'data:', 'blob:'],
    'connect-src': connect,
    'object-src': ["'none'"],
    'base-uri': ["'none'"],
    'form-action': ["'none'"],
    ...(opts.meta ? {} : { 'frame-ancestors': ["'none'"] })
  }
  return Object.entries(directives)
    .map(([name, values]) => `${name} ${values.join(' ')}`)
    .join('; ')
}
