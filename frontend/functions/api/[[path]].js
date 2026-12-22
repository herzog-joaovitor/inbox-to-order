// Cloudflare Pages runs this for /api/*, so the web app and the API share one address.
export const onRequest = ({ request, env }) => env.GATEWAY.fetch(request)
