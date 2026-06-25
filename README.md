# UCS SAN Builder

## Personal Note

This project started as a personal side project to automate UCS SAN access end-to-end: from UCS server profiles'WWPNs, to SAN connectivity through MDS config, all the way to provisioning storage access on the array — in a single workflow instead of jumping between UIs.

It was also a good excuse to experiment with vibe coding — letting an AI assistant take the lead on the parts where I'm less fluent. The Python/Django backend is my comfort zone; the frontend (HTML/CSS/JS templates) is mostly vibe-coded, so apologies in advance to HTML/CSS purists if a few `<div>`s make you wince.

## Overview

UCS SAN Builder is a small Django web app that automates the end-to-end provisioning of SAN access for Cisco UCS servers. Instead of manually coordinating Intersight, MDS switches, and the storage array, you configure your devices once and run a guided "build" workflow that:

1. Pulls a UCS server profile and its associated vHBAs / WWPNs from **Cisco Intersight**.
2. Configures device-aliases and zoning on the **Cisco MDS** switches for both SAN fabrics.
3. Maps LUNs / host groups on the **storage array** (NetApp ONTAP and Hitachi VSP supported). Optionally, creates the boot LUNs.
4. Records each deployment with its status and logs for later review.

## Features

- Device inventory for Cisco Intersight (SaaS / Appliance), Cisco MDS switches, and storage arrays (NetApp, Hitachi), with built-in connectivity tests.
- Guided build wizard: Intersight server profile → MDS zoning → storage host mapping in one flow.
- Live deployment progress and history with per-step logs.

## Tech Stack

- **Backend:** Python 3.13, Django 6
- **Device SDKs/APIs:** `intersight` (Cisco Intersight SDK), NX-API (Cisco MDS), ONTAP REST (NetApp), Hitachi VSP REST
- **Frontend:** Django templates + vanilla HTML/CSS/JS (vibe-coded, see above)
- **Packaging:** [uv](https://docs.astral.sh/uv/) (`pyproject.toml` + `uv.lock`)
- **Runtime:** Docker / Docker Compose, SQLite

## Quick Start (local, without Docker)

Requires Python 3.13 and [uv](https://docs.astral.sh/uv/).

```bash
# install dependencies into a local .venv
uv sync

# apply migrations
uv run python manage.py migrate

# create an admin user (optional, for the Django admin)
uv run python manage.py createsuperuser

# run the dev server
uv run python manage.py runserver
```

App is then available at http://localhost:8000.

## Configuration

All settings are read from environment variables (see [.env.example](.env.example)):

| Variable | Purpose |
| --- | --- |
| `DJANGO_DEBUG` | `True` for development, `False` for production. |
| `DJANGO_SECRET_KEY` | Django secret key. **Must be changed in production.** |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated list of allowed hostnames / IPs. |

Device credentials (Intersight API keys, MDS / storage usernames and passwords) are entered through the web UI and stored in the database.

## Usage

1. Open the app and go to **Devices** to add your MDS switches (one per fabric). Mark one as default per fabric.
2. Go to **Intersight** to add your Intersight account (SaaS or Appliance) and test connectivity. Mark one as default.
3. Go to **Storage** to add your NetApp or Hitachi arrays. Mark one as default.
4. Go to **Build** to launch the wizard: pick an Intersight org → server profile → vHBAs → target storage / LUNs → deploy.
5. Follow the live progress on the **Deploy progress** page; review past runs under deployment history.

## Docker

### Run

```bash
docker-compose up -d --build
```

App is available at http://localhost:8000. SQLite data persists in `./data` (mounted as a volume).

Logs / stop:

```bash
docker-compose logs -f web
docker-compose down
```

### Production

Copy and edit env, then start:

```bash
cp .env.example .env
# set DJANGO_DEBUG=False, a strong DJANGO_SECRET_KEY, and DJANGO_ALLOWED_HOSTS
docker-compose up -d --build
```

Generate a secret key:

```bash
python -c 'from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())'
```

Put a reverse proxy (Nginx/Traefik) in front for HTTPS.

## Disclaimer

This is a personal lab tool. It is not affiliated with or endorsed by Cisco, NetApp, or Hitachi.