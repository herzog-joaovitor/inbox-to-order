// @vitest-environment node
import { expect, test, vi } from 'vitest'
// @ts-expect-error plain JavaScript, deployed as it is
import gateway from '../../gateway/worker.js'
// @ts-expect-error plain JavaScript, deployed as it is
import { onRequest } from '../functions/api/[[path]].js'

function call(
  path: string,
  init?: RequestInit,
  api = vi.fn(async (_url: string, _init: RequestInit) => new Response('ok')),
) {
  const request = new Request(`https://demo.example${path}`, init)
  return { api, response: gateway.fetch(request, { API: { fetch: api } }) as Promise<Response> }
}

test('passes API calls on with the real address of the visitor', async () => {
  const { api, response } = call('/api/orders?x=1', {
    headers: { 'CF-Connecting-IP': '192.0.2.1', 'X-Client-Address': '6.6.6.6', 'X-Visitor': 'v' },
  })
  expect((await response).status).toBe(200)
  const [url, init] = api.mock.calls[0]
  expect(url).toBe('http://api/api/orders?x=1')
  expect((init.headers as Headers).get('X-Client-Address')).toBe('192.0.2.1')
  expect((init.headers as Headers).get('X-Visitor')).toBe('v')
})

test.each([
  ['/erp/orders', { method: 'POST' }, 404],
  ['/api/orders', { method: 'POST', body: 'x' }, 411],
  ['/api/orders', { method: 'POST', body: 'x', headers: { 'Content-Length': '3000001' } }, 413],
])('keeps %s out', async (path, init, status) => {
  const { api, response } = call(path, init)
  expect((await response).status).toBe(status)
  expect(api).not.toHaveBeenCalled()
})

test('says so when the server is down', async () => {
  const { response } = call(
    '/api/health',
    {},
    vi.fn(async () => {
      throw new Error('no tunnel')
    }),
  )
  expect((await response).status).toBe(502)
})

test('the web app hands its API calls to the gateway', async () => {
  const request = new Request('https://demo.example/api/health')
  const answer = new Response('ok')
  const GATEWAY = { fetch: vi.fn(async () => answer) }
  expect(await onRequest({ request, env: { GATEWAY } })).toBe(answer)
  expect(GATEWAY.fetch).toHaveBeenCalledWith(request)
})
