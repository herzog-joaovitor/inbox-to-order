# Deploying at no cost

- **API, worker and database:** Docker Compose on the Oracle Cloud Always Free server that already runs
  [FaceMatch](https://github.com/herzog-joaovitor/FaceMatch), behind its Caddy.
- **Web app:** Cloudflare Pages, built from `frontend/` on every push to `main`.
- **AI:** Cloudflare Workers AI, held to half of its free daily allowance.

## First time

On the server, with this repository cloned next to `FaceMatch`:

```bash
free -h && df -h /                # needs about 1 GB of memory and 3 GB of disk to spare
cd inbox-to-order/deploy
cp .env.example .env && nano .env
docker compose up -d --build
docker compose exec ito-api python -c "import urllib.request as u; print(u.urlopen('http://localhost:8000/api/health').read())"
```

Then let Caddy serve it. This restarts Caddy, so FaceMatch is away for a few seconds:

```bash
cd ../../FaceMatch/deploy
cp ../../inbox-to-order/deploy/facematch.override.yaml compose.override.yaml
docker compose up -d caddy
curl https://orders.64-181-171-239.sslip.io/api/health
curl https://api.64-181-171-239.sslip.io/api/health       # FaceMatch still answers
```

To undo it: `rm compose.override.yaml && docker compose up -d caddy`.

If `docker network ls` shows FaceMatch's network under a name other than `deploy_default`, set
`CADDY_NETWORK` in `.env`.

## Updating

```bash
cd inbox-to-order && git pull && cd deploy && docker compose up -d --build
```
