# Cloud deployment — Oracle Cloud Always Free

> **No credit card?** Oracle requires one even for Always Free. Use the
> card-free path instead: [`GITHUB_FREE.md`](GITHUB_FREE.md) (GitHub Actions +
> Streamlit Community Cloud, $0 and no payment method).

Run the PTM runner **and** dashboard 24/7 on a free cloud VM, independent of
your PC. You get a public HTTPS dashboard protected by a password.

**Stack:** Docker Compose → `runner` (trades) + `dashboard` (Streamlit) +
`caddy` (HTTPS + basic auth).

**Cost:** Oracle Cloud **Always Free** ARM/AMD VM = $0/month. A free
`<ip>.sslip.io` hostname provides DNS, so no domain purchase is needed.

---

## What you need

- An Oracle Cloud account (<https://cloud.oracle.com>, free signup, card for
  identity verification only — Always Free resources are not charged).
- An SSH client (built into Windows 10/11).
- The project tarball built by `deploy/package_for_cloud.ps1`.
- Your OANDA **practice** API token.

---

## Fast path (one command)

Once the VM exists and ports 80/443 are open (Steps 1–2), deploy everything
from Windows in one command:

```powershell
powershell -ExecutionPolicy Bypass -File C:\PTM\deploy\deploy_to_server.ps1 `
    -ServerIp <SERVER_IP> -KeyPath C:\path\to\your-key.key
```

It builds the bundle, uploads it, and runs `deploy/bootstrap.sh` on the server,
which asks for your OANDA token and dashboard password, generates the hash,
writes `deploy/.env`, and starts the stack. Nothing secret is stored on your PC.

The manual steps below are the same process, broken out.

---

## Step 1 — Create the free VM

In the Oracle Cloud console:

1. **Compute → Instances → Create instance**.
2. **Image:** Ubuntu 22.04 (or 24.04).
3. **Shape:**
   - Preferred: **Ampere `VM.Standard.A1.Flex`**, 2 OCPU / 8 GB (Always Free).
     If you see "out of capacity", try 1 OCPU / 6 GB or another availability
     domain.
   - Fallback: **`VM.Standard.E2.1.Micro`** (Always Free, 1 GB RAM). Add swap
     (see Step 3).
4. **Networking:** accept the default VCN, ensure **Assign a public IPv4
   address** is set.
5. **SSH keys:** upload your public key or let Oracle generate a key pair and
   download the private key (`.key`).
6. Create the instance and note its **public IP**.

> Tip: reserve the public IP (Instance → Attached VNICs → Reserved public IP)
> so the address does not change if you restart the instance. If it does
> change, update `DASH_HOST` and restart Caddy.

---

## Step 2 — Open ports 80 and 443 in the VCN

**Networking → Virtual Cloud Networks → your VCN → Security Lists → Default
Security List → Add Ingress Rules.** Add:

| Source      | IP Protocol | Destination Port | Description |
| ----------- | ----------- | ---------------- | ----------- |
| `0.0.0.0/0` | TCP         | `80`             | HTTP (ACME) |
| `0.0.0.0/0` | TCP         | `443`            | HTTPS       |

Port `22` is already open. Everything else stays closed.

---

## Step 3 — Upload the project

On your Windows PC, build and upload the tarball:

```powershell
powershell -ExecutionPolicy Bypass -File C:\PTM\deploy\package_for_cloud.ps1
scp -i C:\path\to\your-key.key C:\PTM\ptm-cloud.tar.gz ubuntu@<SERVER_IP>:/tmp/
```

Then connect and unpack:

```powershell
ssh -i C:\path\to\your-key.key ubuntu@<SERVER_IP>
```

```bash
sudo mkdir -p /opt/ptm
sudo tar -xzf /tmp/ptm-cloud.tar.gz -C /opt/ptm
sudo chown -R ubuntu:ubuntu /opt/ptm
cd /opt/ptm
```

---

## Step 4 — Install Docker and open the OS firewall

```bash
# If you chose the 1 GB E2.1.Micro, add 2 GB swap first:
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab

cd /opt/ptm
sudo bash deploy/setup_vm.sh
```

---

## Step 5 — Configure secrets

```bash
cd /opt/ptm
cp deploy/.env.cloud.example deploy/.env
chmod 600 deploy/.env
nano deploy/.env
```

Fill in:

1. `OANDA_API_TOKEN` — your practice token.
2. `DASH_HOST` — `<SERVER_IP>.sslip.io`
   (e.g. `203.0.113.10.sslip.io`). Do **not** include `https://`.
3. `DASH_USER` — e.g. `ptm`.
4. `DASH_PASS_HASH` — generate it on the server:

   ```bash
   sudo docker run --rm caddy:2.8.4 caddy hash-password --plaintext 'YourStrongPassword'
   ```

   Paste the whole `$2a$...` output as the value.
5. `ACME_EMAIL` — any email you control (for Let's Encrypt).

Save and exit (`Ctrl+O`, `Enter`, `Ctrl+X` in nano).

---

## Step 6 — Start the stack

```bash
cd /opt/ptm
sudo docker compose up -d --build
sudo docker compose ps
sudo docker compose logs -f runner
```

Wait 1–2 minutes for Caddy to obtain the certificate, then open:

```
https://<SERVER_IP>.sslip.io
```

Log in with `DASH_USER` / your password.

---

## Operations

All commands run in `/opt/ptm`.

```bash
# status
sudo docker compose ps

# logs
sudo docker compose logs -f runner
sudo docker compose logs -f dashboard
sudo docker compose logs -f caddy

# restart everything
sudo docker compose restart

# stop everything (keeps data)
sudo docker compose down

# update to a new build (after re-uploading the tarball)
sudo tar -xzf /tmp/ptm-cloud.tar.gz -C /opt/ptm
sudo docker compose up -d --build

# kill switch (pauses NEW entries; open trades keep their SL/TP)
sudo touch state/STOP     # pause
sudo rm state/STOP        # resume

# change the dashboard password
sudo docker run --rm caddy:2.8.4 caddy hash-password --plaintext 'NewPassword'
nano deploy/.env          # update DASH_PASS_HASH
sudo docker compose up -d caddy
```

---

## How it is wired

| Service     | Role | Port |
| ----------- | ---- | ---- |
| `runner`    | `python -m live.runner --execute` (0.5% risk, 2% daily cap) | internal |
| `dashboard` | Streamlit UI | internal `8501` |
| `caddy`     | HTTPS + basic auth reverse proxy | public `80`, `443` |

- `./database` is shared: `forex.db` (backtest) + `runtime.db` (live state).
- `./logs` holds `demo.log` and the Streamlit log.
- `./state/STOP` is the shared kill switch between dashboard and runner.
- All containers use `restart: unless-stopped` and Docker starts on boot, so the
  system survives reboots and SSH disconnects.

---

## Troubleshooting

| Symptom | Fix |
| ------- | --- |
| Dashboard unreachable | Check VCN ingress for 80/443 **and** that `deploy/setup_vm.sh` ran. `sudo docker compose logs caddy`. |
| Certificate not issued | Port 80 must be reachable from the internet. Confirm `DASH_HOST` matches the current public IP. |
| `database is locked` | Should not happen (WAL is on). If it does, ensure only one `runner` container is running. |
| Out of memory on 1 GB VM | Add the 2 GB swap from Step 3, or use the ARM shape. |
| Public IP changed | Update `DASH_HOST` in `deploy/.env`, then `sudo docker compose up -d caddy`. |
| Login loop / password always rejected | Regenerate `DASH_PASS_HASH` and make sure the whole `$2a$...` hash is on one line. If it still fails, paste the hash directly into `deploy/Caddyfile` in place of `{$DASH_PASS_HASH}` and restart Caddy. |

---

## Security notes

- Only **22 / 80 / 443** are exposed at the cloud edge.
- The dashboard is HTTPS-only behind HTTP Basic Auth.
- `deploy/.env` contains the OANDA token — keep `chmod 600`, never commit it.
- Use the **practice** account. Do not put a live trading token on a demo box
  unless you fully understand the risk.
- This is still a **demo validation** deployment, not a proven money-making
  system.
