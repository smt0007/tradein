# Free deployment — GitHub Actions + Streamlit Community Cloud

No payment method, no credit card, no VPS. Everything runs on free tiers of
services you can sign up for with just an email.

| Part | Service | Cost | Card? |
| ---- | ------- | ---- | ----- |
| Trading bot (hourly) | GitHub Actions | Free for public repos | No |
| Dashboard (web) | Streamlit Community Cloud | Free | No |
| State storage | A `state` branch in your repo | Free | No |

**How it works**

- GitHub Actions runs `python -m live.runner --once --execute` once an hour,
  a few minutes after the H1 candle closes.
- The runner's SQLite state is force-pushed to a single-commit `state` branch
  (no history bloat).
- The Streamlit dashboard downloads that `runtime.db`, talks to OANDA for live
  prices/account data, and shows the same UI you already have locally.
- A password gate protects the dashboard page.

> The dashboard is a **demo** view. Streamlit's free tier makes the app public,
> so the password is enforced in-app. Do not put a live trading token here.

---

## Step 1 — Put the code on GitHub

1. Create a free GitHub account if you don't have one.
2. Create a **new public repository** (empty — no README, no .gitignore).
3. From Windows PowerShell, push the project:

```powershell
powershell -ExecutionPolicy Bypass -File C:\PTM\deploy\push_to_github.ps1 `
    -RepoUrl https://github.com/<your-user>/<your-repo>.git
```

The script refuses to commit `.env` files. `database/forex.db` (~27 MB) is
included so the dashboard's backtest tab works. On the first push, Git
Credential Manager opens a GitHub sign-in window. If the repo was created with
a README, the script automatically retries with `--force`.

---

## Step 2 — Add the OANDA secrets

In the GitHub repo: **Settings → Secrets and variables → Actions → New
repository secret**.

| Name | Value |
| ---- | ----- |
| `OANDA_ACCOUNT_ID` | your practice account id (e.g. `101-011-41201743-001`) |
| `OANDA_API_TOKEN` | your OANDA **practice** token |

These are encrypted and never exposed in logs or the repo.

---

## Step 3 — Run the workflow once

1. Open the **Actions** tab.
2. Select **PTM demo trader** → **Run workflow** → **Run workflow**.
3. Wait for the green check. This also creates the `state` branch that the
   dashboard reads.

Check the run log under **Run one trading cycle**. You should see the cycle
start, equity, and either `WAIT` or a signal.

From then on it runs automatically at **:05 every hour (UTC)**.

---

## Step 4 — Deploy the dashboard (free)

1. Go to <https://share.streamlit.io> and sign in with GitHub.
2. **Create app** → **Deploy a public app from GitHub**.
3. Fill in:
   - **Repository:** `<your-user>/<your-repo>`
   - **Branch:** `main`
   - **Main file path:** `dashboard/live_dashboard.py`
4. In **Advanced settings**, set **Python version** to `3.12` if the option is
   shown.
5. Open **Advanced settings → Secrets** and paste the contents of
   [`streamlit_secrets.example.toml`](streamlit_secrets.example.toml), filling
   in the token, your `YOUR_USER/YOUR_REPO`, and a password:

```toml
OANDA_ACCOUNT_ID = "101-011-41201743-001"
OANDA_API_TOKEN = "your-practice-token"
OANDA_ENV = "practice"
OANDA_INSTRUMENT = "GBP_USD"
PTM_STATE_DB_URL = "https://raw.githubusercontent.com/<your-user>/<your-repo>/state/database/runtime.db"
DASH_PASSWORD = "choose-a-strong-password"
```

6. **Deploy**. First build takes a few minutes.
7. Open your app URL (`https://<app-name>.streamlit.app`) and enter the
   password.

The dashboard reads `runtime.db` from the `state` branch on every refresh, so
it stays current as the hourly job runs. (GitHub's raw CDN may lag a few
minutes.)

---

## Verify the deployment

Run the checker with your repo (and optionally the dashboard URL):

```powershell
powershell -ExecutionPolicy Bypass -File C:\PTM\deploy\verify_cloud.ps1 `
    -Repo <your-user>/<your-repo> `
    -StreamlitUrl https://<app-name>.streamlit.app
```

It confirms the repo is public, the workflow file is present, the `state`
branch has a `runtime.db`, and the dashboard responds.

---

## Pause / resume trading

Trading is controlled by the kill switch, not by stopping the workflow.

- **Pause:** repo **Settings → Secrets and variables → Actions → Variables →
  New repository variable** → name `PTM_KILL_SWITCH`, value `1`.
- **Resume:** set it to `0` (or delete it).

Open trades keep their broker-side stop-loss / take-profit while paused; only
new entries are blocked.

---

## Operations

| Task | Where |
| ---- | ----- |
| See a cycle's output | **Actions → PTM demo trader → latest run** |
| Run a cycle now | **Actions → PTM demo trader → Run workflow** |
| Pause new trades | repo variable `PTM_KILL_SWITCH=1` |
| Change risk / RR | edit the `env:` block in `.github/workflows/trader.yml` |
| Rotate the token | update the GitHub secret **and** the Streamlit secret |
| Dashboard password | update `DASH_PASSWORD` in Streamlit secrets |

---

## Good to know

- **Do not run the local services at the same time.** Two runners on the same
  OANDA account can both trade. After the cloud job is green:
  ```powershell
  powershell -ExecutionPolicy Bypass -File C:\PTM\scripts\stop_services.ps1
  powershell -ExecutionPolicy Bypass -File C:\PTM\scripts\deploy_autostart.ps1 -Uninstall
  ```
- **Scheduled runs can be delayed** a few minutes at busy times. That is fine
  for an H1 strategy.
- **GitHub may disable schedules after ~60 days of inactivity.** If runs stop,
  open **Actions** and click **Enable workflow**.
- **Streamlit free apps sleep** when unused; the first visit after a while takes
  ~30 seconds to wake.
- This is still a **demo validation** setup. The GBPUSD edge is modest and not
  guaranteed; the demo is the forward test.
