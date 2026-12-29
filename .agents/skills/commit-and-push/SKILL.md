---
name: commit-and-push
description: >-
  Commits changes to local main and pushes to origin/main
  (https://github.com/dogwooddrivedev/technocop_reslopped.git) after verifying
  no copyrighted ROMs, unwanted build artifacts, or personal identifiers exist.
  Use when the user asks to commit or push to GitHub.
---

# Commit and Push (`main` -> `origin/main`)

Follow these exact steps with as few commands as possible. **Never commit or push copyrighted ROM files (`Technocop (USA).md`, `*.bin`, `*.gen`, `build/*.md`).** Tracking `build/Technocop-Reslopped.ips` is allowed (binary patch diffs only).

## 1. Check status, remote, and local author identity

```bash
git status --short && git log --oneline -n 5 main && git remote -v && git config --local --get user.name && git config --local --get user.email
```

Confirm:
- `origin` points to `https://dogwooddrivedev@github.com/dogwooddrivedev/technocop_reslopped.git`.
- Local `user.name` is `dogwooddrivedev` and `user.email` is `369550673+dogwooddrivedev@users.noreply.github.com`.

## 2. Verify safety, docs, and anonymity

- If this work session changed patches, tools, or ROM knowledge, ensure `STATUS.md`, `docs/BUGS.md`, `docs/MEMORY_MAP.md`, `docs/DESIGN.md`, and `README.md` are updated and `build/Technocop-Reslopped.ips` is freshly built and verified (`python3 tools/build.py --verify` + required `python3 tools/qa_suite.py` checks).
- Stage **only** the files belonging to the changes being committed. Never blindly run `git add -A` or `git add .`.
- Double-check that **no** copyrighted ROMs (`Technocop (USA).md`, `build/*.md`), `build/verify_snaps/`, `build/build_manifest.json`, or interactive MAME runtime files (`cfg/`, `nvram/`, `snap/`, `sta/`) are staged.
- **Mandatory Anonymity Check:** Scan tracked files for any personal identifiers, non-`dogwooddrivedev` GitHub URLs, or local absolute paths:
  ```bash
  git grep -iE "github\.com/[^d]|/Users/" || true
  ```
  **STOP immediately** if any personal identifier or private URL is found; remove the leak before committing.

## 3. Commit to local `main` (skip if nothing needs committing)

```bash
git add <files...> && git commit -m "<short plain message>"
```

Verify the commit author & committer before pushing:

```bash
git log --format="%h %an <%ae> | %cn <%ce> | %s" -n 3 main
```

Confirm both author and committer are `dogwooddrivedev <369550673+dogwooddrivedev@users.noreply.github.com>`.

If the user only asked to **commit** (not push), stop here.

## 4. Push to GitHub

Run `git push` as its own single command (requires network access outside the sandbox):

```bash
git push -u origin main
```
