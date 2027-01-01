# Changelog

All notable changes to the RSS Temple backend. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions are the git tags, which are also the
`murraychristopherson/rss_temple` Docker image tags.

## [Unreleased]

### Upgrading from 0.11.0

- **Database migration (slow on large instances):** `0045` adds an index on `api_feedentry`. It builds the index
  with `CREATE INDEX CONCURRENTLY`, so the app stays usable, but on a large table the build can take minutes and
  uses extra disk (about the size of the `published_at` index). If `0045` fails or is interrupted, Postgres can
  leave an invalid `feedentry_pub_order_feed_idx` behind. Run
  `DROP INDEX CONCURRENTLY feedentry_pub_order_feed_idx;`, then run the migration again.
  `0046` then drops the old `published_at` index (`api_feedent_publish_bdf95e_idx`), which the new index replaces.
- **Database migration:** `0047` drops `api_feedentry` indexes that the queries don't use. On one instance these
  indexes took about 2.2 GB. It drops the indexes on `created_at`, `updated_at`, `is_archived`,
  `feed_id` alone and `language_id` for `LIKE`, and the two full-text search indexes (on entry content and title).
  It replaces the `has_top_image_been_processed` index with a smaller one that holds only unprocessed entries. All
  of it runs `CONCURRENTLY`. If `0047` fails or is interrupted, Postgres can leave an invalid
  `feedentry_top_image_todo_idx` behind. Run `DROP INDEX CONCURRENTLY feedentry_top_image_todo_idx;`, then run the
  migration again.
- **Update the web app at the same time.** Registration needs a web app version with the new challenge. With an older
  one, nobody can register. Everything else keeps working.
- **Registration over plain HTTP:** browsers can only solve the new challenge over HTTPS (or on `localhost`). If you
  serve the web app over plain HTTP, set `APP_ALTCHA_ENABLED=false`.
- **Check `APP_NUM_PROXIES`:** registration is now limited to 20 attempts per hour per client IP. If the app sees your
  proxy's IP instead of the client's, all visitors share that limit.
- **Database migration:** `0048` drops the `api_captcha` table. It only held captchas that were valid for 5 minutes.
- `APP_CAPTCHA_SEND_ANSWER` no longer does anything. Remove it from `.env` if you set it.
- **Check your `true`/`false` settings:** the app now refuses to start if one of them has any other value, such as
  `1`, `yes` or an empty value. Before, such a value counted as `false`. The settings are `APP_DEBUG`,
  `APP_IN_DOCKER`, `APP_ENABLE_SILK`, `APP_SESSION_COOKIE_SECURE`, `APP_CSRF_COOKIE_SECURE`, `APP_EMAIL_USE_TLS`,
  `APP_EMAIL_USE_SSL`, `APP_RSS_REQUESTS_BLOCK_PRIVATE_ADDRESSES` and `APP_ALTCHA_ENABLED`.
- `APP_SESSION_COOKIE_SECURE` and `APP_CSRF_COOKIE_SECURE` now ignore case, like the other settings. If you set
  either to `True`, it counted as `false` before and now turns the `Secure` flag on.

### Added

- `GET /api/registration/challenge` returns a proof-of-work challenge ([ALTCHA](https://altcha.org/)), and
  `POST /api/registration` requires its solution as `altcha`. No third-party service is involved. The new
  `APP_ALTCHA_ENABLED` setting turns it off. The default is `true`.
- A separate rate limit for `POST /api/registration`, per client IP. The new `APP_REGISTRATION_THROTTLE_RATE` setting
  sets it. The default is `20/hour`.

- A time limit on the SQL that the query endpoints run: `POST /api/feeds/query`, `/api/feedentries/query`,
  `/api/feedentries/query/stable/create`, `/api/feedentries/query/stable` and `/api/usercategories/query`. If one
  SQL statement runs longer than the limit, PostgreSQL cancels it and the endpoint returns HTTP 504. The new
  `APP_QUERY_STATEMENT_TIMEOUT_MS` setting sets the limit. The default is `10000` (10 seconds), and `0` disables
  it. The limit applies only to these requests, not to the worker, the scheduler or management commands. Keep it
  below Gunicorn's worker `timeout`.

- A second limit on the total SQL time of one query endpoint request, because a request can run several
  statements. The new `APP_QUERY_TRANSACTION_TIMEOUT_MS` setting sets it. The default is `15000` (15 seconds), and
  `0` disables it. It uses PostgreSQL's `transaction_timeout`, so it needs PostgreSQL 17 or later; on older
  versions only the statement limit applies. When it fires, PostgreSQL closes the connection and the endpoint
  returns HTTP 504.

- A separate per-user rate limit for `POST /api/feeds/query`, `/api/feedentries/query`,
  `/api/feedentries/query/stable/create` and `/api/usercategories/query`, on top of the general per-user limit.
  Requests past it get HTTP 429. The new `APP_QUERY_THROTTLE_RATE` setting sets it. The default is `30/minute`.
  `/api/feedentries/query/stable` is not included: it is cheap, and the web app calls it while scrolling.

### Fixed

- `POST /api/registration` told whether an email address had an account without a solved captcha. Every such answer
  now costs a solved challenge.
- Concurrent requests could register several accounts with one solved captcha. A solution now works once.
- `POST /api/feeds/query` and `GET /api/feed` returned HTTP 500 after 5 seconds when the Dramatiq worker took longer
  than that to compute read/unread or archived counts that were not cached yet. This happened since 0.9.0, because
  redis-py 8 gives every connection a 5-second socket timeout, which cut off the wait for the worker's results. They
  now wait up to 10 seconds, as intended, and then return HTTP 504.
- The read/unread and archived count lookups queued for the Dramatiq worker stayed valid for about 2.8 hours,
  instead of 10 seconds, because of a unit error. A backed-up worker now skips the lookups whose request has already
  given up.

### Removed

- The image and audio captcha, which was often illegible (#38): `/api/captcha`, `/api/captcha/image/<key>`,
  `/api/captcha/audio/<key>`, the `generatetts` command, and `ffmpeg` and `espeak` in the Docker image.

### Changed

- Loading a feed or category view (`POST /api/feedentries/query/stable/create`) is faster when the view has many
  feeds. In that case PostgreSQL did not use the index added in 0.11.0. It walked the entries in date order and read
  the table for each one to check its feed, which took 41 s on one instance with 60 feeds. A new index lets
  PostgreSQL check the feed in the index and read the table only for the matching entries.
- Saving feed entries (scraping) does less index work, and the database needs less disk, because `api_feedentry`
  has 7 fewer indexes. Full-text searches no longer have an index of their own. They already ran through the
  per-feed indexes, so they should be no slower, but a search over many large feeds can now reach the statement
  time limit sooner.
- Settings that take `true` or `false` reject any other value at startup, instead of reading it as `false`. A typo
  could silently turn off the registration challenge, the SSRF guard, secure cookies or email TLS.
- `gunicorn.conf.py` sets `timeout = 30` explicitly. This is Gunicorn's default, so behaviour doesn't change. The
  README's `overrides/gunicorn.conf.py` example sets it too.

## [0.11.0] - 2026-12-02

### Upgrading from 0.10.0

- **Database migration:** `0042` only records the models' display names (`verbose_name`), as the admin shows
  them. It doesn't change the schema. `0043` adds the `is_failed` column to the OPML import progress table. It
  defaults to false, so imports that ran before the upgrade report no failed feeds.
- **Database migration (slow on large instances):** `0044` replaces an index on `api_feedentry`. It builds the new
  index with `CREATE INDEX CONCURRENTLY`, so the app stays usable, but on a large table the build can take
  minutes and uses extra disk (about the size of the old index) until the old index is dropped. If `0044` fails
  or is interrupted, Postgres can leave an invalid `api_feedent_feed_id_412b14_idx` behind. Run
  `DROP INDEX CONCURRENTLY api_feedent_feed_id_412b14_idx;`, then run the migration again.
- **Compose (required):** the `checkready` management command is removed. Older `docker-compose.yml` files call it
  in a `while ! python ./manage.py checkready` loop, which now never ends, so `rss_temple` and
  `rss_temple_schedulerdaemon` hang without starting. Before you pull this image, update `docker-compose.yml` as in
  the README: add the `rss_temple_migrate` and `rss_temple_collectstatic` services, the PostgreSQL and Valkey
  healthchecks, and the `depends_on` that makes the app services wait for them, and remove the `checkready` loops.
- **README-based deploys (recommended):** compare your files with the updated README. Most importantly, add
  `APP_ENABLE_SILK=False`, `APP_ALLOWED_HOSTS` and `APP_CORS_ALLOWED_ORIGINS` to `.env`, and add `preload_app` and
  `workers` to `overrides/gunicorn.conf.py`. Your override replaces the image's file, so without them Gunicorn runs
  one worker and doesn't preload.
- **Proxies and rate limiting (recommended):** set the new `APP_NUM_PROXIES` to the number of reverse proxies in
  front of the app (`2` for the README's setup of the Infrastructure Caddy and the backend's Caddy). In the backend's
  `Caddyfile`, add the global `servers { trusted_proxies static private_ranges }` block from the README. Without both,
  every client shares one throttle bucket, so one client can use up the login and HTTP Basic limits for everyone.
- **Auth email links:** password-reset and email-confirmation emails now link straight to
  `APP_PASSWORD_RESET_CONFIRM_URL_FORMAT` and `APP_ACCOUNT_CONFIRM_EMAIL_URL`. Make sure both point at your web
  app (`/resetpassword` and `/verify`). The old `/api/...` redirect routes stay, so links in emails already sent
  keep working.
- **New settings:** `APP_ALLOWED_HOSTS` (comma-separated, default `*`) and `APP_ACCOUNT_DEFAULT_HTTP_PROTOCOL`
  (default `https` when `APP_IN_DOCKER=true`, otherwise `http`).

### Changed

- Loading a feed or category view (`POST /api/feedentries/query/stable/create`) is much faster on large
  instances. A new index lets PostgreSQL read the entries from the index alone instead of from the table. On one
  instance with 56 subscribed feeds, the query went from 54 s to 0.34 s.
- Registration, password change and password reset confirm now answer every rejected password with `422` and
  one body shape, `{"password": ["<message>", ...]}`, with one message for each rule the password fails. Before,
  only a too-common password or one too similar to the email gave `422` (with one string, not a list), and the
  other rules gave `400`. Use web app images built after this change, which show these messages.
- The README's Compose file and the dev Compose files run `migrate` and `collectstatic` as one-shot services, which
  the app services wait for (`condition: service_completed_successfully`), instead of inside the `rss_temple`
  container's start-up command. A failed migration now stops `docker compose up` with an error. The Dramatiq worker
  waits for migrations too.
- The README's manual-deploy instructions now match the Ansible collection. The changes: settings that were missing
  from `.env` (silk off, allowed hosts, CORS origins, download limit), a separate PostgreSQL role for the app, a
  persisted Valkey volume with an append-only file, Gunicorn workers and `preload_app`, the scheduler's download
  limits, the `createsuperuser` and `setupsocialapps` steps, an internal shared Docker network, an ACME email, the
  web app's CSP, and the landing page's `SITE_URL`, 404 page and per-page OpenGraph tags. The unused `mount/`
  directory is gone.
- HTTP Basic authentication now requires a verified email, as login does, and refuses further attempts with `429`
  after 20 failed attempts from one client IP or for one account in 15 minutes.
- The admin panel's list pages load faster: their feed, subscription and entry counts come from one query.
- Pillow is now 13.0.0 (was 12.3.0) and soupsieve 4.0 (was 2.10).

### Removed

- The `checkready` management command. The Compose files wait for the PostgreSQL healthcheck instead.

### Fixed

- On PostgreSQL, a malformed `locale` (more than two parts, for example `en-US-x`) in a feed or feed entry query
  caused a `500`. It is now rejected with `400`.
- Feed entry queries could repeat or skip entries between pages when several entries had the same sort values
  (for example the same `publishedAt`), because their order was not fixed. Feed entry queries now sort by `uuid`
  last unless `disableDefaultSort` is set, so pages are stable.
- Registration accepted a password that was too similar to the email, because that check never ran. It is now
  rejected with `422`, as it is for password change and password reset.
- The message for a password without a special character showed `%(special_characters)s` instead of the
  characters.
- The README's Compose file mounted the `postgres:18-alpine` data volume at `/var/lib/postgresql/data/`, the
  PostgreSQL 17 location. It now mounts it at `/var/lib/postgresql/`, where the 18 image expects it. Don't change
  the path of a volume that already holds data: see `DB.md` to upgrade an existing database.
- The dev Dramatiq worker exited on start-up, because `-Q` also took the broker module as a queue name.
- The Dramatiq worker kept one PostgreSQL connection open for each worker thread that had run a task. Dramatiq
  starts 8 threads for each CPU, so on a host with many CPUs the worker could use all of PostgreSQL's
  `max_connections`, and API requests then failed with `too many clients already`. The worker now closes its
  connections after each task, as the web app does after each request. The dev Compose files also start a smaller
  worker (`--processes 2 --threads 4`).
- `POST /api/opml` answered every upload from the web app with `400` ("JSON parse error"). With session
  authentication, DRF's CSRF check reads the form data, which ran the JSON parser on the OPML body. The endpoint now
  reads the body as raw bytes, whatever its `Content-Type`, and still applies `DATA_UPLOAD_MAX_MEMORY_SIZE`.
- Feeds subscribed by an OPML import were missing from `/api/feeds/query` (and so from the web app's feed list)
  until the user next subscribed to or unsubscribed from a feed, because the import did not clear the cached list of
  the user's subscriptions.
- `POST /api/opml` failed with `500` for a file with an `outline` that has no `title` attribute, which OPML allows
  (`text` is the required one). It now uses `text` when `title` is missing or blank, and skips folders nested inside
  folders instead of failing on them.
- An OPML import never marked a feed that could not be loaded as finished, so the progress endpoint's
  `finishedCount` stayed below `totalCount` after the import ended.

### Added

- `GET /api/feed/subscribe/progress/<uuid>` now also returns `failedCount` and `failedFeeds` (a list of
  `{"feedUrl", "title"}`), the feeds from an OPML import that were not subscribed because they could not be
  loaded or were removed. `title` is the title from the OPML file, or `null`.

- The `purgearchivedentries` management command, which deletes archived feed entries published before a cutoff
  (3 years ago by default). Favorited entries are kept; classifier label votes on deleted entries are deleted too.
  Dry-run by default; see the README.

### Security

- Failed HTTP Basic authentication attempts were not rate limited, because DRF authenticates before it checks
  throttles. Any endpoint allowed unlimited password guessing.
- Password-reset and email-confirmation links were built from the request's `Host` header, so a forged `Host`
  could make a real email send its token to another domain. The links now come only from settings.
- django-silk stored login and social-login response bodies, so live API tokens were readable by staff at
  `/silk/`. Auth, registration and social endpoints are no longer recorded.
- Applying categories to a feed (`PUT /api/usercategories/apply`) removed every other user's categories from that
  feed. Another user's categories on a shared feed could also make a user's OPML export fail with `500`.

## [0.10.0]

### Upgrading from 0.9.4

- **Database migration:** `0041` adds a `weight` column (default `1.0`) to the three calculated classifier label
  tables. Existing rows keep counting as one vote each.
- **Gunicorn `preload_app`:** the image's `gunicorn.conf.py` now loads the app once in the master process. As a
  result, `kill -HUP` no longer picks up new code: restart the container to deploy a change (`docker compose up -d`
  with a new image does this). Deploys that mount their own `gunicorn.conf.py` (such as the Ansible collection's
  `overrides/gunicorn.conf.py`) keep their own settings, and don't get the memory savings unless they set
  `preload_app = True` too.
- **Schedule:** `label_users` now runs at `30 0 * * *` by default, 30 minutes after `label_feeds`. A
  `schedulerdaemon.json` that sets its own `crontab` for either job is unaffected.

### Added

- The `purgebulkvotes` management command, which deletes every classifier label vote belonging to one account (for
  votes applied in bulk by a script rather than by people). Dry-run by default; see the README.
- Calculated classifier labels carry a `weight`, and label ordering sums the weights instead of counting rows. The
  `CLASSIFIER_LABEL_CALCULATED_WEIGHT` setting (`0.5`) caps a machine-calculated label at half a human vote.
- Gunicorn `preload_app`, with the URL resolver warmed up before workers are forked, so the workers share the loaded
  application's memory.

### Changed

- `label_feeds` and `label_users` are rewritten as chunked aggregate queries.
- The classifier label vote-count cache key is now `..._v2`, as the counts became floats. Old entries expire on
  their own.
- Dependency updates, including Django 6.0.6 → 6.1.2, Django REST framework 3.17.1 → 3.18.3, oauthlib 3.3.1 → 4.0.0,
  cryptography 49.0.0 → 50.0.2, urllib3 2.7.0 → 2.8.0 and sqlparse 0.5.5 → 0.6.0.
- CI runs the tests and lint before publishing an image (for `latest` and for tags), smoke-tests the built image
  with `manage.py check`, and fails if `Pipfile.lock`'s `default` and `develop` sections lock different versions.

### Fixed

- The server crashed at startup with `APP_ENABLE_SILK=false`: `api/signals.py` imported `silk.models`
  unconditionally. This affected every earlier release; Silk's signal handler now only loads when Silk is enabled.
- Images built from `master` after 0.9.4 shipped Django 6.1.1 with Django REST framework 3.17.2, which are
  incompatible, while CI tested Django 6.0.6 (`Pipfile.lock`'s `default` and `develop` sections had drifted apart).
  Both sections now lock Django 6.1.2 and DRF 3.18.3.
- Links in feed content now get `rel="noopener noreferrer"`, so an opened page can't reach back to the reader's tab
  through `window.opener` (reverse tabnabbing).
- `label_users` could see an empty table when it ran at the same time as `label_feeds`, which repopulates it.

### Removed

- The CSS sanitizer for feed content, which was redundant: `style` tags and attributes are already stripped.

## [0.9.4] - 2026-07-02

[Unreleased]: https://github.com/murrple-1/rss_temple/compare/0.11.0...HEAD
[0.11.0]: https://github.com/murrple-1/rss_temple/compare/0.10.0...0.11.0
[0.10.0]: https://github.com/murrple-1/rss_temple/compare/0.9.4...0.10.0
[0.9.4]: https://github.com/murrple-1/rss_temple/releases/tag/0.9.4
