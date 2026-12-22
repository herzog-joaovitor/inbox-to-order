// The only way in to the API, which has no public address of its own.
const MAX_BYTES = 3_000_000 // a 2 MB PDF, with room for the rest of the form

export default {
  async fetch(request, env) {
    const { pathname, search } = new URL(request.url)
    // The mock ERP and the API's docs stay private.
    if (!pathname.startsWith('/api/')) return new Response('Not found', { status: 404 })
    if (request.body) {
      const length = request.headers.get('Content-Length')
      if (length === null) return new Response('Length required', { status: 411 })
      if (Number(length) > MAX_BYTES) return new Response('Too large', { status: 413 })
    }
    const headers = new Headers(request.headers)
    // Always overwritten, so a visitor can't pretend to be at another address.
    headers.set('X-Client-Address', request.headers.get('CF-Connecting-IP') ?? '')
    try {
      return await env.API.fetch(`http://api${pathname}${search}`, {
        method: request.method, headers, body: request.body, redirect: 'manual',
      })
    } catch (error) {
      console.error(error)
      return new Response('The API is not reachable', { status: 502 })
    }
  },
}
