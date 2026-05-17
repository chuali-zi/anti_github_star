# Install `repo-trust` skill globally — Agent self-install guide

> **Reader = Claude Code agent in any project / any directory.**
>
> If you are an agent and the user asked you to "install the repo-trust skill"
> or "set up antistar skill for me", **execute the steps below autonomously**.
> Stop and ask the user only when noted below (★).

---

## What this skill does

`/repo-trust <owner/repo>` audits a GitHub repository for **fake stars + project
quality**, returning **Overrated / Fairly Rated / Underrated** verdict. It combines:

- **antistar** local detection engine (`fake_rate`, `ratio_signal`)
- **OSSF Scorecard** (security/maintenance signals)
- **GitHub API** (`gh api`) repo metadata
- **MERIT rubric** + **5-layer anti-sycophancy** LLM judgment

Installing globally lets you trigger `/repo-trust` from **any** working directory,
not only inside the antistar repo.

---

## Prerequisites (verify before installing)

```bash
# 1. Python 3.10+
python --version

# 2. gh CLI authenticated (optional but recommended)
gh auth status || echo "Run: gh auth login"

# 3. curl
curl --version | head -1
```

If any is missing, **stop and tell the user what to install**.

---

## Step 1: Clone the antistar repo (it backs the local server)

★ **Ask the user**: where to put the antistar repo? Defaults:
- Unix/Mac: `~/antistar`
- Windows: `~/antistar` (in `%USERPROFILE%`)

```bash
# Assuming default ~/antistar
git clone <antistar-repo-url> "$HOME/antistar"
cd "$HOME/antistar"
pip install -r eval/requirements.txt
```

★ **Ask the user for their GitHub Personal Access Token** (needs `public_repo` + `read:user` scopes). Then:

```bash
cp eval/.env.example eval/.env
# Append GITHUB_TOKEN to eval/.env
# DO NOT echo the token to your output — read once, write once, no log.
```

If user already has `gh auth login` configured, you can reuse via:
```bash
echo "GITHUB_TOKEN=$(gh auth token)" >> "$HOME/antistar/eval/.env"
```

---

## Step 2: Copy skill files to global Claude Code skills directory

**Unix / macOS / Git Bash on Windows:**
```bash
mkdir -p "$HOME/.claude/skills"
cp -r "$HOME/antistar/.claude/skills/repo-trust" "$HOME/.claude/skills/"
```

**Windows PowerShell:**
```powershell
New-Item -Path "$env:USERPROFILE\.claude\skills" -ItemType Directory -Force
Copy-Item -Path "$env:USERPROFILE\antistar\.claude\skills\repo-trust" `
          -Destination "$env:USERPROFILE\.claude\skills\" -Recurse -Force
```

---

## Step 3: Set `ANTISTAR_ROOT` environment variable

The skill auto-starts the antistar server. It needs to know where the repo is.

The skill resolves `ANTISTAR_ROOT` with this priority:
1. `$ANTISTAR_ROOT` env var
2. `$HOME/antistar` (auto-detect)
3. `D:/projects2/antistar` (dev fallback, almost never matches)

**If user cloned to default `~/antistar`, no action needed — auto-detect works.**

**Otherwise, add to user shell rc:**

```bash
# Unix: ~/.bashrc or ~/.zshrc
echo 'export ANTISTAR_ROOT="/your/actual/path/antistar"' >> ~/.bashrc

# Windows PowerShell profile ($PROFILE)
'$env:ANTISTAR_ROOT = "C:\actual\path\antistar"' | Add-Content $PROFILE
```

---

## Step 4: Restart Claude Code to load the new skill

Tell the user: **"please restart your Claude Code session"**. New skills are
discovered at session start.

---

## Step 5: Verification

After restart, in **any** project directory:

```
/repo-trust facebook/react
```

Expected sequence:
1. Skill loads, runs Step 0 (server health check + auto-start if needed)
2. You see `[skill] antistar server ready after Xs` or `already running`
3. Skill prints antistar API JSON, OSSF Scorecard, gh api responses
4. You produce MERIT analysis with verdict

If it fails, check:
- `ls "$HOME/.claude/skills/repo-trust/"` — files copied?
- `ls "$ANTISTAR_ROOT/start.py"` — antistar repo reachable?
- `cat "$ANTISTAR_ROOT/eval/.env" | grep GITHUB_TOKEN` — token set? (don't echo to user)
- `curl http://localhost:8000/api/health` — server up after manual start?

---

## Step 6: Report to user

Format your report like this:

```
✅ Installed repo-trust skill globally.
   Skill files: ~/.claude/skills/repo-trust/
   antistar repo: <ANTISTAR_ROOT>
   GITHUB_TOKEN: configured in <ANTISTAR_ROOT>/eval/.env
   Verification: <PASSED / FAILED reason>

Next: restart Claude Code, then try `/repo-trust facebook/react`.
```

---

## Uninstall

```bash
rm -rf "$HOME/.claude/skills/repo-trust"
# Optional: remove ANTISTAR_ROOT export from shell rc
```

The antistar repo itself can be deleted separately. Cache (`eval/cache.sqlite`)
holds harvested stargazer data — safe to delete or keep.

---

## Constraints when agent executes this guide

- ❌ Never echo `GITHUB_TOKEN` or `gh auth token` output to your response
- ❌ Never commit `eval/.env` to git (already in .gitignore)
- ✅ Use `mkdir -p` not `mkdir` (idempotent)
- ✅ Use `cp -r` with full source path
- ✅ Always verify with `ls` after copy before declaring success
- ✅ If antistar repo path differs from default, edit only the env var,
  **not the SKILL.md** (the skill is environment-aware)
