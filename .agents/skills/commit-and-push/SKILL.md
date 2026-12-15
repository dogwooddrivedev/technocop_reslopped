---
name: commit-and-push
description: >-
  Commits changes to local main and pushes to origin/main, and optionally syncs
  and pushes a strictly anonymized snapshot to the public remote (public-main ->
  public/main) after verifying no copyrighted ROMs or personal identifiers exist.
  Use when the user asks to commit or push to GitHub.
---

# Commit and Push (`origin` & `public`)

Follow these exact steps with as few commands as possible. **Never commit or push copyrighted ROM files (`Technocop (USA).md`, `*.bin`, `*.gen`, `build/*.md`).** Tracking `build/Technocop-Reslopped.ips` is allowed (binary patch diffs only).

## Remotes & Branches
- `origin`: private/primary remote, tracks local `main` -> `origin/main`.
- `public`: anonymous public mirror (`https://github.com/dogwooddrivedev/technocop_reslopped.git`), pushes from orphan branch `public-main` -> `public/main`.
- **Never** merge `main` into `public-main` (that would leak `main`'s commit history and author metadata).

## 1. Check status once

```bash
git status --short && git log --oneline -n 5 main && git remote -v
```

## 2. Verify safety & docs

- If this work session changed patches, tools, or ROM knowledge, ensure `STATUS.md`, `docs/MEMORY_MAP.md`, `docs/DESIGN.md`, and `README.md` are updated and `build/Technocop-Reslopped.ips` is freshly built (`python3 tools/build.py --verify`).
- Stage **only** the files belonging to the changes being committed. Never blindly run `git add -A` or `git add .`.
- Double-check that **no** copyrighted ROMs (`Technocop (USA).md`, `build/*.md`), `build/verify_snaps/`, `build/build_manifest.json`, or interactive MAME runtime files (`cfg/`, `nvram/`, `snap/`, `sta/`) are staged.

## 3. Commit to local `main` (skip if nothing needs committing)

```bash
git add <files...> && git commit -m "<short plain message>"
```

If the user only asked to **commit** (not push), stop here.

## 4. Push `main` to `origin`

Run `git push` as its own single command (requires network access outside the sandbox):

```bash
git push -u origin main
```

## 5. Sync & Push to `public` (`dogwooddrivedev/technocop_reslopped.git`)

Every time you update `public`, perform the **Mandatory Anonymity Verification** before pushing:

1. **Sync tree from `main` onto `public-main` without merging history:**
   ```bash
   git checkout public-main && git rm -rf --quiet . && git checkout main -- .
   ```
2. **Mandatory Anonymity Verification (MUST return zero matches / only `dogwooddrivedev`):**
   - Scan all staged/tracked files for personal identifiers, non-public GitHub URLs, or local absolute paths (also check for any personal name/username):
     ```bash
     git grep -iE "github\.com/[^d]|/Users/" || true
     ```
     **STOP immediately** if any personal identifier or private repo URL is found; remove the leak before committing.
   - Verify no copyrighted ROMs or unwanted `build/` artifacts are staged:
     ```bash
     git status --short
     ```
3. **Commit on `public-main` with explicit `dogwooddrivedev` identity (both author AND committer):**
   ```bash
   git -c user.name="dogwooddrivedev" -c user.email="369550673+dogwooddrivedev@users.noreply.github.com" commit -m "<short plain message>"
   ```
4. **Verify full `public-main` commit history identity before pushing:**
   ```bash
   git log --format="%h %an <%ae> | %cn <%ce> | %s" public-main
   ```
   Confirm **every single commit** shows `dogwooddrivedev <369550673+dogwooddrivedev@users.noreply.github.com>` for both author and committer.
5. **Push to `public` (its own single command, outside sandbox if needed) and switch back to `main`:**
   ```bash
   git push -u public public-main:main
   ```
   Then return to `main`:
   ```bash
   git checkout main
   ```
