<div align="center">
  <img src=".github/resources/logo.png" height="180px" width="auto" alt="rss temple logo">
  <br />
  <h2 style="font-size: 32px;">
    RSS Temple
  </h2>

  <h3 style="font-size: 25px;">
    A fast, powerful, self-hostable RSS reader.
  </h3>
  <br/>

[![license-badge-img]][license-badge]
[![release-badge-img]][release-badge]
[![Docker][docker-pulls-badge-img]][docker-pulls-badge]
[![CircleCI][circleci-badge-img]][circleci-badge]
[![codecov][codecov-badge-img]][codecov-badge]

  </div>
</div>

# Table of Contents

- [Table of Contents](#table-of-contents)
- [Overview](#overview)
  - [Features](#features)
  - [Preview](#preview)
- [Installation](#installation)
- [Technical Support](#technical-support)
- [Project Support](#project-support)

# Overview

RSS Temple is a fast, powerful, and self-hostable RSS/Atom reader, with a light, clean UI, and powerful subscription and search features.

It was original written as a personal attempt to reproduce the feeling of [Google Reader](https://en.wikipedia.org/wiki/Google_Reader), but with some of the features that I liked from [Feedly](https://feedly.com), without needing to pay the subscription cost.

The official deployment of this project is at [rsstemple.com](https://rsstemple.com), but I have no issue with this project being forked or redeployed.

My hope is that one day, this project be fully home-lab ready - so please, open a PR to help make this a reality.

---

It is made up of 3 projects - a landing page, an app frontend, and an app backend.

* The landing page code can be found [here](https://github.com/murrple-1/rss_temple_ui/tree/master/rss-temple-home).
* The app frontend code can be found [here](https://github.com/murrple-1/rss_temple_ui/tree/master/rss-temple-web-app).
* The backend code can be found [here](https://github.com/murrple-1/rss_temple).

Additionally, there is an Ansible collection (code available [here](https://github.com/murrple-1/ansible-collection-rss-temple), Ansible Galaxy deployment [here](https://galaxy.ansible.com/ui/repo/published/murrple_1/rss_temple/)) and a Terraform project (available [here](https://github.com/murrple-1/terraform-rss-temple)) which are intended to make deployment as easy as possible.

## Features

- Subscribe to any RSS or Atom feed
- Can't find the feed URL? No problem, RSS Temple will find it for you
- Fast, full-text search
- Keyboard shortcuts

## Preview

|                                       🖥 Desktop                                       |                                                           📱 Mobile                                                            |
| :------------------------------------------------------------------------------------: | :----------------------------------------------------------------------------------------------------------------------------: |
| <img src=".github/resources/screenshots/preview-desktop.png" alt="desktop preview" /> | <img style="width: 500px; aspect-ratio: auto;" src=".github/resources/screenshots/preview-mobile.png" alt="mobile preview" /> |
| <img src=".github/resources/screenshots/preview-desktop-dark.png" alt="desktop preview dark" /> | <img style="width: 500px; aspect-ratio: auto;" src=".github/resources/screenshots/preview-mobile-dark.png" alt="mobile preview dark" /> |

# Installation

## Ansible (recommended)

Assuming you want to install everything on your current (local) machine:

```bash
# install the Ansible collection
ansible-galaxy collection install murrple_1.rss_temple
# sets up the shared infrastructure for the 3 projects
ansible-playbook --connection=local --inventory localhost, murrple_1.rss_temple.pre_rss_temple
# deploy the app backend
ansible-playbook --connection=local --inventory localhost, murrple_1.rss_temple.rss_temple
# deploy the app frontend
ansible-playbook --connection=local --inventory localhost, murrple_1.rss_temple.rss_temple_web_app
# deploy the landing page
ansible-playbook --connection=local --inventory localhost, murrple_1.rss_temple.rss_temple_home
```

The playbooks never overwrite a config file that already exists. When a new version of a file differs from yours,
they write it next to yours as `<file>.<timestamp>`, and you merge the two by hand. To only write the config files,
without starting anything, run the `_config` variant of a playbook (for example
`murrple_1.rss_temple.rss_temple_config`).

The collection opens only SSH, 80 and 443 in the firewall, and does not harden the rest of the server. See the
[collection's README](https://github.com/murrple-1/ansible-collection-rss-temple#hardening-the-server) for the
hardening it recommends.

## Manual

These steps make the same setup as the Ansible collection. If they disagree, the collection is the reference.

### RSS Temple Infrastructure

Ensure [Docker](https://docs.docker.com/engine/install/) is installed.

Open only ports 22 (SSH), 80 and 443 in the host firewall. Nothing else needs to be reachable from outside.

```bash
# create the shared Docker network. It is internal: the Caddy containers on it reach each other, not the internet
docker network create --internal global_rss_temple_net
```

Create a directory `/opt/rss_temple/rss_temple_infra/`.

In the new directory, create the following files - editing them as needed:

`/opt/rss_temple/rss_temple_infra/docker-compose.yml`
```yaml
services:
  caddy:
    image: caddy:2-alpine
    restart: always
    ports:
      - '80:80'
      - '443:443'
    volumes:
      - caddy_data:/data/
      - ./Caddyfile:/etc/caddy/Caddyfile
    networks:
      - default
      - global_rss_temple_net
volumes:
  caddy_data:
networks:
  global_rss_temple_net:
    external: true
```

`/opt/rss_temple/rss_temple_infra/Caddyfile`
```
{
  email admin@rsstemple.com
}

https://api.rsstemple.com {
  log

  encode gzip

  reverse_proxy caddy-rss_temple:8000
}

http://api.rsstemple.com {
  respond "The API is only accessible over HTTPS" 403 {
    close
  }
}

app.rsstemple.com {
  log

  encode gzip

  reverse_proxy caddy-rss_temple_web_app:4200
}

rsstemple.com {
  log

  encode gzip

  reverse_proxy caddy-rss_temple_home:3000
}
```

Replace `rsstemple.com` with your top-level domain, and `admin@rsstemple.com` with the email address for your
ACME (Let's Encrypt) account.

Start the containers with `docker compose up -d`.

### RSS Temple Backend

Create a directory `/opt/rss_temple/rss_temple/`, and also `/opt/rss_temple/rss_temple/overrides/`.

Create the following files - editing them as needed:

`/opt/rss_temple/rss_temple/docker-compose.yml`
```yaml
x-rss-temple-image: &rss-temple-image
  image: 'murraychristopherson/rss_temple:latest'

x-rss-temple-depends-on: &rss-temple-depends-on
  depends_on:
    postgresql:
      condition: service_healthy
    valkey:
      condition: service_healthy
    rss_temple_migrate:
      condition: service_completed_successfully

services:
  valkey:
    image: valkey/valkey:8-alpine
    command: valkey-server /usr/local/etc/valkey/valkey.conf
    restart: always
    volumes:
      - valkey_data:/data/
      - ./overrides/valkey.conf:/usr/local/etc/valkey/valkey.conf
    networks:
      - rss_temple_net
    healthcheck:
      test: ['CMD-SHELL', '[ "$$(valkey-cli ping)" = PONG ]']
      interval: 5s
      timeout: 5s
      retries: 6
      start_period: 30s
  postgresql:
    image: postgres:18-alpine
    restart: always
    shm_size: '256m'
    expose:
      - '5432'
    env_file:
      - .env
    volumes:
      - db_data:/var/lib/postgresql/
    networks:
      - rss_temple_net
    healthcheck:
      test: ['CMD-SHELL', 'pg_isready -h 127.0.0.1 -U "$${POSTGRES_USER:-postgres}" -d "$${POSTGRES_DB:-postgres}"']
      interval: 5s
      timeout: 5s
      retries: 6
      start_period: 60s
  caddy-rss_temple:
    image: caddy:2-alpine
    restart: always
    expose:
      - '8000'
    volumes:
      - ./Caddyfile:/etc/caddy/Caddyfile
      - caddy_data:/data/
      - django_static:/srv/
    networks:
      - rss_temple_net
      - global_rss_temple_net
  # One-shot: applies migrations, then exits. The long-running services wait for it to finish successfully
  rss_temple_migrate:
    <<: *rss-temple-image
    command: python ./manage.py migrate
    depends_on:
      postgresql:
        condition: service_healthy
    environment:
      APP_IN_DOCKER: 'true'
    env_file:
      - .env
    volumes:
      - ./overrides/local_settings.py:/code/rss_temple/local_settings.py
    networks:
      - rss_temple_net
  # One-shot: copies static files into the volume Caddy serves, then exits
  rss_temple_collectstatic:
    <<: *rss-temple-image
    command: python ./manage.py collectstatic --noinput
    environment:
      APP_IN_DOCKER: 'true'
    env_file:
      - .env
    volumes:
      - ./overrides/local_settings.py:/code/rss_temple/local_settings.py
      - django_static:/code/_static/
    networks:
      - rss_temple_net
  rss_temple:
    <<: *rss-temple-image
    command: gunicorn -b 0.0.0.0:8000 rss_temple.wsgi:application
    depends_on:
      postgresql:
        condition: service_healthy
      valkey:
        condition: service_healthy
      rss_temple_migrate:
        condition: service_completed_successfully
      rss_temple_collectstatic:
        condition: service_completed_successfully
    restart: always
    environment:
      APP_IN_DOCKER: 'true'
      MALLOC_CONF: background_thread:true,max_background_threads:1,metadata_thp:auto,dirty_decay_ms:30000,muzzy_decay_ms:30000
      #APP_DEBUG: 'true'
      #APP_DJANGO_DB_BACKEND_LOG_LEVEL: DEBUG
    env_file:
      - .env
    volumes:
      - ./overrides/local_settings.py:/code/rss_temple/local_settings.py
      - ./overrides/gunicorn.conf.py:/code/gunicorn.conf.py
    networks:
      - default  # necessary, because functionality requires making calls to the external internet
      - rss_temple_net
  rss_temple_dramatiq:
    <<: [*rss-temple-image, *rss-temple-depends-on]
    command: dramatiq api_dramatiq.main -Q rss_temple
    restart: always
    environment:
      APP_IN_DOCKER: 'true'
      MALLOC_CONF: background_thread:true,max_background_threads:1,metadata_thp:auto,dirty_decay_ms:30000,muzzy_decay_ms:30000
    env_file:
      - .env
    volumes:
      - ./overrides/local_settings.py:/code/rss_temple/local_settings.py
    networks:
      - default  # necessary, because functionality requires making calls to the external internet
      - rss_temple_net
  rss_temple_schedulerdaemon:
    <<: [*rss-temple-image, *rss-temple-depends-on]
    command: >
      sh -c "
        python ./manage.py checkclassifierlabels

        exec python ./manage.py schedulerdaemon /schedulerdaemon.json
      "
    restart: always
    environment:
      APP_IN_DOCKER: 'true'
      MALLOC_CONF: background_thread:true,max_background_threads:1,metadata_thp:auto,dirty_decay_ms:30000,muzzy_decay_ms:30000
    env_file:
      - .env
    volumes:
      - ./schedulerdaemon.json:/schedulerdaemon.json
      - ./overrides/local_settings.py:/code/rss_temple/local_settings.py
    networks:
      - rss_temple_net
volumes:
  valkey_data:
  db_data:
  caddy_data:
  django_static:
networks:
  global_rss_temple_net:
    external: true
  rss_temple_net:
    internal: true
```

`/opt/rss_temple/rss_temple/.env`
```sh
TZ=UTC
DJANGO_SETTINGS_MODULE=rss_temple.settings

POSTGRES_USER=postgres
POSTGRES_PASSWORD='CHANGE_ME_POSTGRES_ADMIN_PASSWORD'
POSTGRES_DB=postgres

APP_DEBUG=False
APP_ENABLE_SILK=False

APP_DB_HOST=postgresql
APP_DB_NAME=postgres
APP_DB_USER=monk
APP_DB_PASSWORD='CHANGE_ME_APP_POSTGRES_PASSWORD'

APP_REDIS_URL=redis://valkey:6379

APP_SECRET_KEY='CHANGE_ME_SECRET_KEY'

APP_SESSION_COOKIE_DOMAIN=.rsstemple.com
APP_CSRF_TRUSTED_ORIGINS=https://api.rsstemple.com,https://app.rsstemple.com
APP_CSRF_COOKIE_DOMAIN=.rsstemple.com
APP_CORS_ALLOWED_ORIGINS=https://app.rsstemple.com
APP_ALLOWED_HOSTS=api.rsstemple.com

APP_NUM_PROXIES=2

APP_DOWNLOAD_MAX_BYTE_COUNT=1000000

APP_EMAIL_HOST=
APP_EMAIL_PORT=587
APP_EMAIL_HOST_USER=
APP_EMAIL_HOST_PASSWORD=
APP_EMAIL_USE_TLS=True
APP_EMAIL_USE_SSL=False
APP_EMAIL_TIMEOUT=10.0
APP_DEFAULT_FROM_EMAIL=

APP_ACCOUNT_CONFIRM_EMAIL_URL='https://app.rsstemple.com/verify?token=%(key)s'
APP_ACCOUNT_EMAIL_VERIFICATION_SENT_URL=https://app.rsstemple.com/emailsent
APP_PASSWORD_RESET_CONFIRM_URL_FORMAT='https://app.rsstemple.com/resetpassword?token=%(token)s&userId=%(userId)s'
APP_SOCIAL_CONNECTIONS_URL=https://app.rsstemple.com/main/profile
APP_SOCIAL_SIGNUP_URL=https://app.rsstemple.com/register
```

Replace `rsstemple.com` with your top-level domain.

Generate, or otherwise replace, the passwords/secret keys (values start with `'CHANGE_ME_'`) with secure alternatives.

> *TODO*: I should integrate some secret management.

`POSTGRES_*` is the PostgreSQL admin account. The app connects as `APP_DB_USER`, a role with fewer privileges that
you create below.

You'll want to setup the `APP_EMAIL_*` variables, to setup email verification.

`APP_CORS_ALLOWED_ORIGINS` must be the web app's origin. Without it, the web app can't call the API. `APP_ALLOWED_HOSTS`
is the API's domains; requests with any other `Host` header are rejected.

`APP_ENABLE_SILK` turns off the django-silk request profiler, which is on by default and records request and
response bodies.

Registering an account requires a proof-of-work challenge ([ALTCHA](https://altcha.org/)), which the web app solves in
the background. Browsers can only solve it over HTTPS (or on `localhost`). If you serve the web app over plain HTTP,
set `APP_ALTCHA_ENABLED=False`. `APP_REGISTRATION_THROTTLE_RATE` limits registration attempts per client IP (default
`20/hour`).

`APP_NUM_PROXIES` is the number of reverse proxies in front of the app (here, the RSS Temple Infrastructure Caddy and the Caddy above), so rate limiting sees the real client IP. Change it if you add or remove a proxy, such as a CDN.

`/opt/rss_temple/rss_temple/schedulerdaemon.json`
```json
{
    "archive_feed_entries": {},
    "delete_old_job_executions": {},
    "extract_top_images": {
        "responseMaxByteCount": 1000000
    },
    "feed_scrape": {
        "responseMaxByteCount": 1000000,
        "shouldScrapeDeadFeeds": true
    },
    "flag_duplicate_feeds": {},
    "label_feeds": {},
    "label_users": {},
    "purge_duplicate_feed_urls": {},
    "purge_expired_data": {},
    "setup_subscriptions": {
        "responseMaxByteCount": 1000000
    },
    "ignore_missed_top_images": {}
}
```

Keep `responseMaxByteCount` equal to `APP_DOWNLOAD_MAX_BYTE_COUNT` in `.env`.

`/opt/rss_temple/rss_temple/Caddyfile`
```
{
        servers {
                # trust the `X-Forwarded-For` set by the RSS Temple Infrastructure Caddy (only reachable over
                # the Docker networks), so it's appended to rather than replaced with that Caddy's IP
                trusted_proxies static private_ranges
        }
}

:8000 {
        encode gzip

        @nocache {
                path *.manifest *.appcache *.html *.xml *.json
        }
        header @nocache {
                ?Cache-Control "no-cache"
        }

        @yearcache {
                path *.css *.js
        }
        header @yearcache {
                ?Cache-Control "max-age=31536000"
        }

        handle_path /static* {
                root * /srv
                file_server
        }

        @web {
                path *
        }
        reverse_proxy @web rss_temple:8000
}
```

`/opt/rss_temple/rss_temple/overrides/local_settings.py`
```python
import warnings

from html5lib.constants import DataLossWarning

warnings.simplefilter("ignore", category=DataLossWarning)
```

`/opt/rss_temple/rss_temple/overrides/gunicorn.conf.py`
```python
worker_class = "gthread"
workers = 3  # the number of vCPUs + 1
threads = 2
capture_output = True
accesslog = "-"
# Keep it above APP_QUERY_STATEMENT_TIMEOUT_MS (10 seconds by default)
timeout = 30

# Load the app once in the master and fork, so workers share its memory. `kill -HUP` then no longer picks up new
# code: restart the container instead
preload_app = True


def on_starting(server):
    # Also import the view/serializer tree before forking (Django otherwise loads it lazily, per worker)
    from rss_temple.preload import warm_url_resolver

    count = warm_url_resolver()
    server.log.info("pre-fork URL resolver warmup: %d root pattern(s)", count)
```

Set `workers` to the number of vCPUs on the server plus 1.

This file replaces the `gunicorn.conf.py` in the image, so it must set `preload_app` itself. With `preload_app`,
`kill -HUP` no longer reloads new application code into running workers. To deploy a code change, restart the
`rss_temple` container (`docker compose up -d` with a new image does this), and don't signal the existing one.

`/opt/rss_temple/rss_temple/overrides/valkey.conf`
```
maxmemory 0
maxmemory-policy noeviction
# Log every write so queued Dramatiq jobs survive a restart (at most ~1 second of writes is lost)
appendonly yes
appendfsync everysec
```

Start PostgreSQL on its own, and create the role the app connects as. Use the `APP_DB_USER` and
`APP_DB_PASSWORD` values from `.env`:

```sh
docker compose up -d --wait postgresql
docker compose exec postgresql psql -U postgres -d postgres -c "
CREATE USER monk WITH PASSWORD 'CHANGE_ME_APP_POSTGRES_PASSWORD';
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL PRIVILEGES ON TABLES TO monk;
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO monk;
GRANT ALL ON SCHEMA public TO monk;
ALTER ROLE monk SET client_encoding TO 'utf8';
ALTER ROLE monk SET default_transaction_isolation TO 'read committed';
ALTER ROLE monk SET timezone TO 'UTC';
"
```

Start the other containers. This waits for the migrations to finish:

```sh
docker compose up -d --wait
```

Create an admin account (it prompts for the password):

```sh
docker compose exec rss_temple python ./manage.py createsuperuser --email you@example.com
```

To let users log in with Google and Facebook, register the apps. Use your domain, a site name, and the client IDs
and secrets from Google and Facebook:

```sh
docker compose exec rss_temple python ./manage.py setupsocialapps \
  rsstemple.com 'RSS Temple' \
  CHANGE_ME_GOOGLE_CLIENT_ID CHANGE_ME_GOOGLE_SECRET \
  CHANGE_ME_FACEBOOK_APP_ID CHANGE_ME_FACEBOOK_SECRET
```

### Purging bulk-applied classifier votes

`ClassifierLabelFeedEntryVote` is meant to record human votes. If labels were
ever applied in bulk by a script, those rows outweigh real votes in the label
ordering the voting UI presents. `purgebulkvotes` removes every vote belonging
to one account.

It is **dry-run by default** — it prints a per-label breakdown and deletes
nothing:

```sh
docker compose exec rss_temple python ./manage.py purgebulkvotes \
  --user-email you@example.com
```

Pass `--no-dry-run` to actually delete:

```sh
docker compose exec rss_temple python ./manage.py purgebulkvotes \
  --user-email you@example.com --no-dry-run
```

Deletion is batched; pass `--batch-size` to change how many rows are deleted
per transaction (default `5000`):

```sh
docker compose exec rss_temple python ./manage.py purgebulkvotes \
  --user-email you@example.com --no-dry-run --batch-size 1000
```

**Take a backup first** — see `DB.md`. This is not reversible.

### Purging old archived feed entries

`purgearchivedentries` deletes archived feed entries published more than 3
years ago. Unarchived entries are never touched. Entries that someone has
favorited are kept. Classifier label votes on deleted entries are deleted too.

It is **dry-run by default** — it prints the cutoff and the number of matching
entries, and deletes nothing:

```sh
docker compose exec rss_temple python ./manage.py purgearchivedentries
```

Pass `--no-dry-run` to actually delete:

```sh
docker compose exec rss_temple python ./manage.py purgearchivedentries --no-dry-run
```

Change the cutoff with `--older-than-years` (default `3`), or give a date with
`--before` (`YYYY-MM-DD`, UTC midnight). Pass only one of them:

```sh
docker compose exec rss_temple python ./manage.py purgearchivedentries \
  --before 2022-01-01 --no-dry-run
```

Deletion is batched; pass `--batch-size` to change how many entries are deleted
per transaction (default `5000`).

**Take a backup first** — see `DB.md`. This is not reversible.

### RSS Temple Frontend

Create a directory `/opt/rss_temple/rss_temple_web_app/`, and also `/opt/rss_temple/rss_temple_web_app/custom_html/`.

In the new directory, create the following files - editing them as needed:

`/opt/rss_temple/rss_temple_web_app/docker-compose.yml`
```yaml
x-rss-temple-web-app-image: &rss-temple-web-app-image
  image: 'murraychristopherson/rss_temple_web_app:latest'

services:
  caddy-rss_temple_web_app:
    <<: *rss-temple-web-app-image
    command: >
      ash -c "
        if [ -e /custom_html/index.head.html ]; then
          echo 'customizing /srv/index.html...'
          sed -i -e \"/<!-- DEPLOYMENT HEAD START -->/,/<!-- DEPLOYMENT HEAD END -->/{/<!-- DEPLOYMENT HEAD START -->/{r /custom_html/index.head.html
      p};/<!-- DEPLOYMENT HEAD END -->/!d}\" /srv/index.html
          echo 'done'
        fi
        exec caddy run --config /etc/caddy/Caddyfile --adapter caddyfile
      "
    restart: always
    expose:
      - '4200'
    volumes:
      - caddy_data:/data/
      - caddy_config:/config/
      - ./Caddyfile:/etc/caddy/Caddyfile
      - ./config.json:/srv/assets/config.json
      - ./custom_html/:/custom_html/
    networks:
      - rss_temple_web_app_net
      - global_rss_temple_net
volumes:
  caddy_data:
  caddy_config:
networks:
  global_rss_temple_net:
    external: true
  rss_temple_web_app_net:
    internal: true
```

`/opt/rss_temple/rss_temple_web_app/Caddyfile`
```
:4200 {
  header {
    X-Content-Type-Options "nosniff"
    X-Frame-Options "DENY"
    Content-Security-Policy "default-src 'none'; script-src 'self' apis.google.com connect.facebook.net; connect-src 'self' https://api.rsstemple.com *.facebook.com; img-src * data: blob:; style-src 'self' 'unsafe-inline'; base-uri 'self'; form-action 'self'; font-src 'self' data:; frame-src *; media-src blob:"
    Strict-Transport-Security "max-age=31536000; includeSubDomains"
  }

  root * /srv/
  file_server
  try_files {path} /index.html
}
```

`/opt/rss_temple/rss_temple_web_app/config.json`
```json
{
  "apiHost": "https://api.rsstemple.com",
  "clientRepoUrl": "https://github.com/murrple-1/rss_temple_ui",
  "facebookAppId": "CHANGE_ME_FACEBOOK_APP_ID",
  "googleClientId": "CHANGE_ME_GOOGLE_CLIENT_ID",
  "issueTrackerUrl": "https://github.com/murrple-1/rss_temple/issues",
  "onboardingYoutubeEmbededUrl": "https://www.youtube.com/embed/dQw4w9WgXcQ",
  "serverRepoUrl": "https://github.com/murrple-1/rss_temple",
  "privacyPolicyUrl": "https://rsstemple.com/privacy",
  "tosUrl": "https://rsstemple.com/tos",
  "forceLabelThreshold": 0.5,
  "extraNavLinks": [],
  "donationBadges": [],
  "lemmyInstanceSuggestions": [
    "lemmy.world",
    "lemmy.ml",
    "lemm.ee",
    "lemmy.zip"
  ],
  "mastodonInstanceSuggestions": ["mastodon.social", "mastodon.online"]
}
```

Replace `rsstemple.com` with your top-level domain.

Replace the app IDs (values start with `'CHANGE_ME_'`) with your own IDs (this allows for SSO login).

`/opt/rss_temple/rss_temple_web_app/custom_html/index.head.html`
```html
<meta property="og:title" content="RSS Temple App" />
<meta property="og:image" content="https://app.rsstemple.com/assets/images/og_image.jpg" />
<meta property="og:url" content="https://app.rsstemple.com" />
<meta property="og:type" content="website" />
<meta property="og:description" content="The Zen of Syndication" />
```

Replace `rsstemple.com` with your top-level domain.

Start the containers with `docker compose up -d`.

### RSS Temple Landing Page

Create a directory `/opt/rss_temple/rss_temple_home/`, and also `/opt/rss_temple/rss_temple_home/custom_html/`.

In the new directory, create the following files - editing them as needed:

`/opt/rss_temple/rss_temple_home/docker-compose.yml`
```yaml
x-rss-temple-home-image: &rss-temple-home-image
  image: 'murraychristopherson/rss_temple_home:latest'

services:
  # One-shot: gives the site volume to the user the build runs as, then exits
  init-rss_temple_home:
    image: alpine:3
    volumes:
      - caddy_srv:/srv/
    command: chown -R 1000:1000 /srv/
    network_mode: none
  caddy-rss_temple_home:
    image: caddy:2-alpine
    restart: always
    expose:
      - '3000'
    volumes:
      - caddy_data:/data/
      - caddy_config:/config/
      - caddy_srv:/srv/
      - ./Caddyfile:/etc/caddy/Caddyfile
    networks:
      - rss_temple_home_net
      - global_rss_temple_net
  rss_temple_home:
    <<: *rss-temple-home-image
    command: >
      ash -c "
        [ \"$$(ls -A /srv/)\" ] || echo '<html><body><h1>Building Site...</h1></body></html>' > /srv/index.html
        yarn build

        rm -rf /srv/* && cp -R /build/_site/* /srv/

        while :; do
          sleep 3600
        done
      "
    restart: always
    env_file:
      - .env
    environment:
      CUSTOM_HTML_DIR: '/custom_html/'
    volumes:
      - caddy_srv:/srv/
      - ./custom_html/:/custom_html/
    networks:
      - rss_temple_home_net
    depends_on:
      init-rss_temple_home:
        condition: service_completed_successfully
volumes:
  caddy_data:
  caddy_config:
  caddy_srv:
networks:
  global_rss_temple_net:
    external: true
  rss_temple_home_net:
    internal: true
```

`/opt/rss_temple/rss_temple_home/.env`
```sh
SITE_URL=https://rsstemple.com
WEB_APP_URL=https://app.rsstemple.com
TWITTER_X_URL=https://x.com/rsstemple
FB_URL=https://www.facebook.com/RSSTemple/
INSTA_URL=https://www.instagram.com/rsstempleapp/
```

`SITE_URL` is the landing page's own URL, used for canonical links and the sitemap. Point the social URLs at your
own socials, if you'd like.

`/opt/rss_temple/rss_temple_home/Caddyfile`
```
:3000 {
  encode zstd gzip

  header {
    X-Content-Type-Options "nosniff"
    X-Frame-Options "DENY"
    Content-Security-Policy "default-src 'none'; script-src 'self'; connect-src 'self'; img-src 'self'; style-src 'self' 'unsafe-inline' fonts.googleapis.com; base-uri 'self'; form-action 'self'; font-src 'self' fonts.gstatic.com"
    Strict-Transport-Security "max-age=31536000; includeSubDomains"
  }

  root * /srv/
  file_server

  handle_errors 404 {
    rewrite * /404.html
    file_server
  }
}
```

The following files are custom HTML injected into each page. You can arguably put any HTML you want, but the examples below are a good start. Switch out `rsstemple.com` for whatever your top-level domain is.

`/opt/rss_temple/rss_temple_home/custom_html/index.head.html`
```html
<meta property="og:title" content="RSS Temple" />
<meta property="og:image" content="https://rsstemple.com/media/og_image.jpg" />
<meta property="og:url" content="https://rsstemple.com/" />
<meta property="og:type" content="website" />
<meta property="og:description" content="The Zen of Syndication" />
```

`/opt/rss_temple/rss_temple_home/custom_html/contact.html`
```html
<section class="app--legal">
  <h2>Email</h2>
  <p>
    <a href="mailto:test@test.com">test@test.com</a>
  </p>
</section>
```

`/opt/rss_temple/rss_temple_home/custom_html/contact.head.html`
```html
<meta property="og:title" content="RSS Temple: Contact" />
<meta property="og:image" content="https://rsstemple.com/media/og_image.jpg" />
<meta property="og:url" content="https://rsstemple.com/contact/" />
<meta property="og:type" content="website" />
<meta property="og:description" content="The Zen of Syndication" />
```

`/opt/rss_temple/rss_temple_home/custom_html/privacy.html`
```html
<section class="app--legal">
  <p>Last Revised: <strong>[ DATE ]</strong></p>
  <h2>Your Privacy Policy</h2>
  <!-- fill this out however you like -->
</section>
```

`/opt/rss_temple/rss_temple_home/custom_html/privacy.head.html`
```html
<meta property="og:title" content="RSS Temple: Privacy" />
<meta property="og:image" content="https://rsstemple.com/media/og_image.jpg" />
<meta property="og:url" content="https://rsstemple.com/privacy/" />
<meta property="og:type" content="website" />
<meta property="og:description" content="The Zen of Syndication" />
```

`/opt/rss_temple/rss_temple_home/custom_html/tos.html`
```html
<section class="app--legal">
  <p>Last Revised: <strong>[ DATE ]</strong></p>
  <h2>Your Terms of Service</h2>
  <!-- fill this out however you like -->
</section>
```

`/opt/rss_temple/rss_temple_home/custom_html/tos.head.html`
```html
<meta property="og:title" content="RSS Temple: Terms of Service" />
<meta property="og:image" content="https://rsstemple.com/media/og_image.jpg" />
<meta property="og:url" content="https://rsstemple.com/tos/" />
<meta property="og:type" content="website" />
<meta property="og:description" content="The Zen of Syndication" />
```

# Technical Support

If you have any issues with RSS Temple, please [open an issue](https://github.com/murrple-1/rss_temple/issues/new) in this repository.

# Project Support

Consider supporting the development of this project on Ko-Fi. All funds will be used to cover the costs of hosting, development, and maintenance of RSS Temple.

<a href="https://ko-fi.com/murraychristopherson">
  <img src="https://storage.ko-fi.com/cdn/brandasset/v2/support_me_on_kofi_badge_red.png" width="150" height="auto" alt="Ko-Fi">
</a>

[license-badge-img]: https://img.shields.io/github/license/murrple-1/rss_temple?style=for-the-badge&color=a32d2a
[license-badge]: LICENSE
[release-badge-img]: https://img.shields.io/github/v/release/murrple-1/rss_temple?style=for-the-badge
[release-badge]: https://github.com/murrple-1/rss_temple/releases
[docker-pulls-badge-img]: https://img.shields.io/docker/pulls/murraychristopherson/rss_temple?style=for-the-badge&label=pulls
[docker-pulls-badge]: https://hub.docker.com/r/murraychristopherson/rss_temple
[circleci-badge-img]: https://img.shields.io/circleci/build/github/murrple-1/rss_temple?style=for-the-badge
[circleci-badge]: https://dl.circleci.com/status-badge/redirect/gh/murrple-1/rss_temple/tree/master
[codecov-badge-img]: https://img.shields.io/codecov/c/github/murrple-1/rss_temple?style=for-the-badge
[codecov-badge]: https://codecov.io/gh/murrple-1/rss_temple
