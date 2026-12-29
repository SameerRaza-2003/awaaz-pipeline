# Deploying Awaaz: frontend on Vercel, backend and trained models on your PC

```
 phone / laptop anywhere
        │  https://awaaz.vercel.app            (Vercel, free: the Next.js frontend)
        │
        │  API calls and live updates (SSE) go straight to:
        ▼
 https://<your-pc>.<tailnet>.ts.net            (Tailscale Funnel, free: fixed HTTPS address)
        │
        ▼  this PC
 backend   127.0.0.1:8000   FastAPI, SQLite, scheduler, agents (hosted LLM via OpenRouter)
 ML server 127.0.0.1:8100   the six trained models on the GPU: never reachable from outside
```

## Why this design

| Choice | Reason |
|---|---|
| Frontend on Vercel | Free, HTTPS, global CDN; the frontend holds no secrets. |
| Backend on the PC, not a free cloud host | The backend keeps state (SQLite, the escalation scheduler, live event streams). Free hosts (Render, Koyeb) sleep after idle minutes and wipe the disk on restart: escalations would stop and cases would be lost. |
| Trained models on the PC | They need the GPU (16 GB). No free host offers one that stays up. |
| Tailscale Funnel, not ngrok or a Cloudflare quick tunnel | Free, a fixed address that survives restarts (set once on Vercel), no interstitial page that would break live updates, no domain to buy. |
| Only the backend is exposed | The ML server listens on 127.0.0.1 only; the backend calls it locally. |
| Browser calls the backend directly (`NEXT_PUBLIC_API_URL`) | Live updates are long-lived streams; sending them through Vercel's proxy would add a hop and time limits. Bearer tokens, no cookies, so cross-origin calls are simple. |

**Trade-off:** the app is online only while the PC is on and the script is running.

## Safeguards when the backend is public

`scripts/serve_public.ps1` sets `PUBLIC_DEPLOYMENT=true`. The backend then:

- **refuses to start** while `POLICE_DEMO_PASSWORD`, `OVERSIGHT_PASSWORD`, `REVIEWER_PASSWORD` or `POLICE_SERVICE_KEY`
  is unchanged, or `DATA_ENCRYPTION_KEY` is empty. It names the settings, never their values;
- **removes `/api/demo/reset`**, which wipes every case and has no login;
- **limits per client address**: 300 requests an hour to the routes that spend model credit or create records
  (`LIMIT_NETWORK`), and 20 sign-in attempts per 15 minutes on every login (`LIMIT_LOGINS`). The per-device limits
  trust an id the browser sends, so a script could dodge them. Emergency routes are never limited;
- **trusts `X-Forwarded-For` only from 127.0.0.1**, where the tunnel connects, and listens only there.

Also consider `OUTBOUND_MODE=sandbox` with an `OUTBOUND_ALLOWLIST` for a public demo: in `live` mode a stranger
pressing the emergency button reaches the default trusted contact (calls to one contact are capped at 4 per 30 min).

## One-time setup

### 1. Secrets in `.env` (repository root, never committed)

```ini
POLICE_DEMO_PASSWORD=<new>
OVERSIGHT_PASSWORD=<new>
REVIEWER_PASSWORD=<new>
POLICE_SERVICE_KEY=<long random>
DATA_ENCRYPTION_KEY=<long random>
```

Generate random values with `python -c "import secrets; print(secrets.token_urlsafe(32))"`.

### 2. Tailscale Funnel

```powershell
winget install Tailscale.Tailscale
tailscale up                       # sign in in the browser
tailscale funnel 8000              # the first time, it prints a link to enable Funnel for your tailnet; open it
```

### 3. Vercel

1. vercel.com, **Add New → Project**, import the GitHub repository.
2. **Root Directory:** `frontend`. Framework: Next.js (detected).
3. **Environment variables:**
   - `NEXT_PUBLIC_API_URL` = the address `serve_public.ps1` prints, e.g. `https://awaaz-pc.tail1234.ts.net`
   - `NEXT_PUBLIC_GOOGLE_MAPS_API_KEY` if you use the map
4. Deploy. Your address is `https://<project>.vercel.app`.

`NEXT_PUBLIC_*` values are built into the pages, so change them on Vercel and redeploy. The Funnel address does
not change, so this is needed once.

## Every time

```powershell
.\scripts\serve_public.ps1 -Origin https://<project>.vercel.app   # ML server, backend (public mode), Funnel
.\scripts\serve_public.ps1 -Status
.\scripts\serve_public.ps1 -Stop                                  # closes the public address too
```

Add `-PreviewPattern 'https://<project>-[a-z0-9-]+-<team-slug>\.vercel\.app'` to let Vercel preview builds call the
backend. Keep the team slug in it: a bare `<project>-*.vercel.app` would also admit anyone else's project with a
similar name.
Add `-NoModels` to run without the GPU models.

Then open `https://<project>.vercel.app/gateway` (AI control center), sign in as staff and apply **Trained models**.
The choice is saved in the database and survives restarts.

Logs are in `logs/` (`backend.err.log`, `ml.err.log`).

## Checks

```powershell
curl https://<your-pc>.<tailnet>.ts.net/healthz      # from any network: ai_setup.trained_models should be true
curl http://<your-pc-lan-ip>:8100/health             # must fail: the ML server is not exposed
```
