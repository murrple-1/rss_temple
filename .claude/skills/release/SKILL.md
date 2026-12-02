---
name: release
description: Use when the user asks to cut, tag, publish, ship or prepare a new release or version of the RSS Temple backend (the murraychristopherson/rss_temple Docker image), or asks whether a backend release reached Docker Hub.
---

# Releasing the backend

A release is a git tag on `master`. When you push it, CircleCI runs `test` and `lint`, and then `build_tag`
pushes `murraychristopherson/rss_temple:<tag>` to Docker Hub. The tag is created by `gh release create`, whose
body is the version's `CHANGELOG.md` section. Tags are bare versions (`0.10.0`, not `v0.10.0`).

This skill is the one exception to AGENTS.md's "do not create git tags" rule. It allows one tag, after the user
says yes at gate 2. It stops when the image is on Docker Hub. It does not deploy to a server.

## 1. Preflight (read-only)

```sh
git fetch origin --tags
git status --short --untracked-files=no            # must be empty
last=$(git describe --tags --abbrev=0 origin/master)
git log --oneline "$last"..origin/master
gh api repos/murrple-1/rss_temple/commits/$(git rev-parse origin/master)/status --jq '.state'   # success
gh pr list --state open
```

If the tree has uncommitted changes, ask the user whether to stash them or to work in a worktree. Stop and
report if CI is not `success`, or there are no commits since `$last`. List the open
PRs, Dependabot's too, and ask if any must go in first. Wait for the answer. Work from `origin/master`, not
the local checkout, which may be on another branch.

## 2. Pick the version

Versions are `0.MINOR.PATCH` until 1.0.

- **Minor**: a migration, a new, removed or renamed `APP_*` setting, command or endpoint, a changed response shape, a
  Compose or gunicorn change, or any "Upgrading from" note.
- **Patch**: only fixes and dependency bumps, and no "Upgrading from" note.

Tell the user the version and give one line on why. If the choice is not clear, ask.

## 3. Release PR

Run `git switch -c chore/changelog-<version> --no-track origin/master`.

First, check that `[Unreleased]` covers every commit since `$last` that an API client, web app user or operator
would notice: behaviour, settings, security fixes, and bumps of major dependencies. A new setting also needs an
"Upgrading from" note. Leave out tests, CI, docs and minor dependency bumps. Add what is missing. The user
reviews these entries in the gate 1 diff.

Then edit `CHANGELOG.md`:

1. Rename `## [Unreleased]` to `## [<version>] - <YYYY-MM-DD>` (today). Keep its `### Upgrading from <last>`
   subsection.
2. Add an empty `## [Unreleased]` above it.
3. At the bottom, add or update the links, newest first:
   `[Unreleased]: https://github.com/murrple-1/rss_temple/compare/<version>...HEAD` and
   `[<version>]: https://github.com/murrple-1/rss_temple/compare/<last>...<version>`.

Commit with the subject `Release <version>`. **Gate 1:** show the diff and ask before you run
`git push -u origin chore/changelog-<version>` and `gh pr create`. The PR body gives the version and why, and the
upgrade notes in short. The user merges it.

## 4. Gate 2: the tag

After the merge, run `git fetch origin` and use `sha=$(git rev-parse origin/master)`. Check that
`git show $sha:CHANGELOG.md` has `## [<version>]`. Wait until `ci/circleci: test` and `lint` are `success` on
`$sha`, and don't go on while they are `pending`. If a codecov status fails, tell the user, but it doesn't block
the release.

Write the notes to `notes.md` in the session's scratchpad directory. They are the section body without its heading:

```sh
git show "$sha:CHANGELOG.md" \
  | awk -v v="<version>" '$0 ~ "^## \\[" v "\\]" {f=1; next} /^## \[/ {f=0} f' > <scratchpad>/notes.md
```

Then show the user this block and wait for an explicit yes:

```
Release <version> of rss_temple
Commit:   <sha> (<subject>), CI: success
Previous: <last>
Publishes: murraychristopherson/rss_temple:<version> (cannot be taken back)
Notes:    <path to notes.md>, <first lines of the notes>
Command:  gh release create <version> --target <sha> --title <version> --notes-file <path>
```

On yes, run that command exactly. A yes to gate 1 does not cover gate 2.

## 5. Verify the publish

The image exists only if Docker Hub says so. The tag pipeline runs the full test suite first (0.10.0 took about an hour). Wait for it with Monitor
and an until-loop on the status below, not with repeated sleeps. Then check both of these:

```sh
gh api repos/murrple-1/rss_temple/commits/<version>/status \
  --jq '.statuses[] | "\(.context) \(.state)"'         # ci/circleci: build_tag success
curl -s https://hub.docker.com/v2/repositories/murraychristopherson/rss_temple/tags/<version> \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("name"), d.get("last_updated"))'
```

If `build_tag` fails, report it with its `target_url` from the status. Do not delete or move the tag.

## 6. Report and hand off

Report the release URL, the image tag and the Docker Hub `last_updated`. Then tell the user about the sibling
repos:

- **Ansible** (`../ansible-collection-rss-temple`): if the release has "Upgrading from" steps for `.env`,
  Compose, gunicorn or the scheduler, the Ansible templates and that repo's `CHANGELOG.md` must match. Check this
  and say what is missing. Do not edit that repo unless asked.
- **Web app** (`../rss_temple_ui`): if a response shape changed, the web app needs a release that matches.

## Common mistakes

| Mistake | Instead |
| --- | --- |
| `git tag` and `git push origin <tag>`, then a release | One `gh release create --target <sha>` |
| Tagging local `master` or a commit you didn't check | The fetched `origin/master` merge commit, with CI `success` |
| Calling it published because CI is green | Check the Docker Hub tag |
| A `v` prefix, or no date in the changelog heading | `0.11.0`, and `## [0.11.0] - 2026-12-02` |
