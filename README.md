# GitHub Review Profile Builder

Build a team review profile from a GitHub organization's top contributors, then use it to generate PR reviews that reflect the team's collective standards and technical judgment.

## What's in this repo

### `setup.py`

An interactive setup script that discovers the top contributors in a GitHub organization and collects their contribution data. It:

1. Scans repositories in the org to find top contributors by commit count
2. Displays a numbered list and prompts you to select which contributors to include
3. Runs `collect_contributions.py` for each selected contributor

### `collect_contributions.py`

A Python script that scrapes a single GitHub user's contributions across an organization using the GitHub API. It collects:

- **PR reviews** — PRs where the user left review comments, inline feedback, or review verdicts
- **Authored issues** — Issues filed by the user, including follow-up comments
- **Authored PRs** — PRs written by the user, with their own comments

Output is written as structured Markdown files. The script handles GitHub API rate limiting, pagination, and is idempotent (skips already-fetched items).

### `PERSONA_PROMPTS.md`

Prompts for the two-phase review profile generation workflow: parallel analysis of PR reviews, authored issues, and authored PRs across all selected contributors, followed by synthesis into a single team review profile document.

### `.claude/skills/build-review-profile/`

A Claude Code skill that orchestrates the full workflow as a slash command. See [Using with Claude Code](#using-with-claude-code) below.

## Setup

```bash
pip install -r requirements.txt
export GITHUB_TOKEN=ghp_...
```

You need a **GitHub personal access token** (`GITHUB_TOKEN`). Without one, GitHub's API rate limits are severely restrictive. Create one at [github.com/settings/tokens](https://github.com/settings/tokens) — no special scopes are needed for public repos.

## Usage

### Quick start

```bash
python setup.py <org>
```

This discovers the top 10 contributors, lets you select which ones to include, and collects their contribution data into `<org>-contributions/`.

### Options

```bash
python setup.py <org> \
    --max-repos 50 \       # repos to scan for contributors (default: 50)
    --top 10 \             # number of top contributors to show (default: 10)
    --max-reviews 200 \    # max PR reviews per user (default: 200)
    --max-issues 200 \     # max issues per user (default: 200)
    --max-authored-prs 50  # max authored PRs per user (default: 50)
```

### Collecting a single user

You can still collect data for a single user directly:

```bash
python collect_contributions.py <username> <org>
```

Run `python collect_contributions.py --help` for all options.

### Output structure

The setup script creates an `<org>-contributions/` directory with:

| Path | Contents |
|---|---|
| `selected-users.txt` | Manifest of selected contributors |
| `<username>/pr-reviews/` | PRs reviewed, with inline comments and verdicts |
| `<username>/issues/` | Authored issues with follow-up comments |
| `<username>/pr-authored/` | Authored PRs with descriptions and comments |

## Workflow

1. **Discover & Collect** — Run `setup.py <org>` to find top contributors, select which to include, and scrape their GitHub history
2. **Analyze** — Use the prompts in `PERSONA_PROMPTS.md` to analyze the raw data into pattern reports across all selected contributors
3. **Build profile** — Distill the analyses into a team review profile (`review-profile.md`)
4. **Review** — Use the profile as context for an AI agent to review PRs according to the team's standards

## Using with Claude Code

### Slash command (recommended)

This repo includes a Claude Code skill at `.claude/skills/build-review-profile/`. In Claude Code, invoke it with:

```
/build-review-profile <org>
```

This runs the entire workflow end-to-end: installs dependencies, discovers contributors, collects data, analyzes patterns, and synthesizes the review profile. The output is written to `<org>-contributions/review-profile.md`.

### One-off review via CLI

Pass the review profile as a system prompt with `-p` and ask Claude to review a PR by URL:

```bash
claude -p "$(cat <org>-contributions/review-profile.md)" \
    "Review this PR: https://github.com/<org>/<repo>/pull/123"
```

### Persistent project instructions via `CLAUDE.md`

For ongoing use, add the review profile to a `CLAUDE.md` file in your project root. Claude Code automatically reads this file as context for every session.

```bash
cp <org>-contributions/review-profile.md CLAUDE.md
```

You can also prepend a short instruction header:

```bash
{
  echo "# Team Review Profile"
  echo ""
  echo "When reviewing PRs, follow the team review standards below."
  echo ""
  cat <org>-contributions/review-profile.md
} > CLAUDE.md
```

### One-off review with a local diff

Pipe `gh pr diff` output alongside the profile to review changes without navigating to GitHub:

```bash
claude -p "$(cat <org>-contributions/review-profile.md)

Review the changes in this diff and provide feedback according to the team standards described above:

$(gh pr diff 123)"
```

## Build a review profile with Cursor

The fastest way to build a review profile is to open this repository in [Cursor](https://cursor.sh) and let the AI agent drive the entire workflow. Copy the prompt below into Cursor's chat (Agent mode), replacing `<org>` with the GitHub organization you want to analyze.

**Before you start:**

- You need a **GitHub personal access token** (`GITHUB_TOKEN`). Create one at [github.com/settings/tokens](https://github.com/settings/tokens) — no special scopes are needed for public repos.
- The script is idempotent, so you can start with a quick run and re-run with higher limits later without re-fetching existing files.
- Profile generation is a **two-phase** process: first, three parallel analyses (PR reviews, authored issues, authored PRs), then a synthesis step that merges them into a single `review-profile.md`.

### The prompt

````text
Build a team review profile for the <org> organization.
Follow these steps in order:

1. SETUP
   - Run `pip install -r requirements.txt` to install dependencies.
   - Make sure GITHUB_TOKEN is set in the environment (it is required to avoid
     GitHub API rate limiting). If it is not set, stop and ask me to provide it.

2. DISCOVER AND COLLECT
   Run `python setup.py <org>` to discover the top contributors and collect
   their data. The script will prompt me to select which contributors to
   include.

   For a quick sample (faster, good for testing), pass lower limits:
   ```
   python setup.py <org> \
       --max-reviews 30 --max-issues 20 --max-authored-prs 15
   ```

   Ask me whether I want a sample or the full dataset before running.

3. ANALYZE (Phase 1)
   Read the three Phase 1 analysis prompts from PERSONA_PROMPTS.md. Read
   selected-users.txt to know which user subdirectories to read from.

   For each prompt, read files from every selected user's subdirectory under
   <org>-contributions/ and produce a combined analysis. Write each analysis
   to a file:
   - <org>-contributions/analysis-pr-reviews.md
   - <org>-contributions/analysis-issues.md
   - <org>-contributions/analysis-authored-prs.md

4. SYNTHESIZE (Phase 2)
   Read the Phase 2 synthesis prompt from PERSONA_PROMPTS.md. Combine the three
   analysis documents into a single team review profile. Write the result to:
   - <org>-contributions/review-profile.md

5. DONE
   Tell me the review profile is ready and show me a brief summary of the
   team's review standards. The full profile is in
   <org>-contributions/review-profile.md.
````
