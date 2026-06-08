---
description: Build a team review profile from the top contributors in a GitHub organization. Use when the user wants to create review standards, build a reviewer profile, or analyze how a team reviews code.
argument-hint: "<org>"
arguments: [org]
allowed-tools:
  - Bash(python *)
  - Bash(pip *)
  - Read
  - Write
  - Grep
  - Glob
---

Build a team review profile for the **$org** organization.
Follow these steps in order:

## 1. SETUP

- Run `pip install -r requirements.txt` to install dependencies.
- Verify `GITHUB_TOKEN` is set in the environment (required for GitHub API
  access). If it is not set, stop and ask the user to provide it.

## 2. DISCOVER AND COLLECT

Run `python setup.py $org` to discover the top contributors and collect their
data. The script will:

1. Scan repositories in the org to find top contributors by commit count.
2. Display a numbered list and prompt the user to select which contributors
   to include.
3. Run `collect_contributions.py` for each selected contributor, writing
   output to `$org-contributions/<username>/`.

Wait for the script to complete before proceeding. It writes a manifest at
`$org-contributions/selected-users.txt` listing the selected contributors.

## 3. ANALYZE (Phase 1)

Read the three Phase 1 analysis prompts from `PERSONA_PROMPTS.md`. Read the
`selected-users.txt` manifest to know which user subdirectories to read from.

For each prompt, read files from **every** selected user's subdirectory under
`$org-contributions/` and produce a combined analysis. Read at least 20-25
files per data category, sampling across all selected users.

Write each analysis to a file:
- `$org-contributions/analysis-pr-reviews.md`
- `$org-contributions/analysis-issues.md`
- `$org-contributions/analysis-authored-prs.md`

## 4. SYNTHESIZE (Phase 2)

Read the Phase 2 synthesis prompt from `PERSONA_PROMPTS.md`. Combine the three
analysis documents into a single team review profile. Write the result to:
- `$org-contributions/review-profile.md`

## 5. DONE

Tell the user the review profile is ready and show a brief summary of the
team's review standards. The full profile is in
`$org-contributions/review-profile.md`.
