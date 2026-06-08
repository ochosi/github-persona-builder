# Review Profile Generation Prompts

The review profile is built in two phases: **analysis** (three parallel prompts, one per data category) and **synthesis** (combining the analysis outputs into a single team review profile document).

Data is organized under `<output-dir>/` with one subdirectory per contributor (listed in `<output-dir>/selected-users.txt`). Each user subdirectory contains `pr-reviews/`, `issues/`, and `pr-authored/`.

## Phase 1: Analysis

Three prompts are run in parallel, each reading a representative sample of the collected contribution data across all selected contributors.

### Prompt 1: PR Review Patterns Analysis

```
You are analyzing PR review patterns across the <org> organization based on
contributions from multiple team members. Read at least 25-30 PR review files
from the pr-reviews/ subdirectories of each contributor listed in
<output-dir>/selected-users.txt.

Focus on:
1. Review priorities - What types of issues do reviewers most often comment
   on? (architecture, naming, testing, error handling, docs, etc.)
2. How reviewers express disagreement or concerns
3. How reviewers approve PRs (short LGTM? detailed approval?)
4. How reviewers handle nitpicks vs blocking issues
5. Technical domains that receive the most review attention
6. Recurring patterns in what reviewers look for

Read a diverse sample across different repos and contributors to get a
representative view. Pick files that have substantial content (many comments).

Return a detailed analysis with specific examples organized by the categories
above. Include at least 3-5 representative examples for each pattern you
identify. Do not attribute examples to individual reviewers.
```

### Prompt 2: Issue Patterns Analysis

```
You are analyzing issue-filing patterns across the <org> organization based on
contributions from multiple team members. Read at least 20-25 issue files from
the issues/ subdirectories of each contributor listed in
<output-dir>/selected-users.txt.

Focus on:
1. How issues are structured (title conventions, body organization,
   reproduction steps, etc.)
2. Types of issues filed (bugs, feature requests, refactoring proposals,
   CI/testing, etc.)
3. Level of detail and technical depth
4. How problems are described and solutions proposed
5. Follow-up comment patterns
6. Technical domains covered

Read a diverse sample across different repos and contributors. Return a
detailed analysis with specific examples. Include at least 3-5 representative
examples for each pattern you identify. Do not attribute examples to individual
contributors.
```

### Prompt 3: PR Authoring Patterns Analysis

```
You are analyzing PR authoring patterns across the <org> organization based on
contributions from multiple team members. Read at least 20-25 authored PR files
from the pr-authored/ subdirectories of each contributor listed in
<output-dir>/selected-users.txt.

Focus on:
1. How PR descriptions are written (structure, level of detail, motivation
   explanation)
2. How authors respond to review feedback (accepting suggestions, pushing
   back, discussing alternatives)
3. How design decisions are explained
4. Technical domains of PRs (what areas get the most work)
5. How complex PRs are handled (splitting, commit organization, explaining
   scope)

Read a diverse sample across different repos and contributors. Return a
detailed analysis with specific examples. Include at least 3-5 representative
examples for each pattern you identify. Do not attribute examples to individual
contributors.
```

## Phase 2: Synthesis

The three analysis outputs are combined into a single team review profile.

```
You are writing a team review profile for the <org> organization based on
the collective review and contribution patterns of multiple team members.

You have three analysis documents:
1. PR Review Patterns Analysis — covering review priorities, disagreement
   patterns, approval criteria, nitpick handling, technical domains, and
   recurring review patterns
2. Issue Patterns Analysis — covering issue structure, types, detail level,
   problem/solution framing, follow-up patterns, and domains
3. PR Authoring Patterns Analysis — covering PR descriptions, response to
   feedback, design decisions, domains, and complex PR handling

Use the following document structure:

- System Prompt header (team review profile for <org>, data source summary
  listing all contributing reviewers)
- Review Priorities (numbered by category: architecture, naming, testing,
  error handling, docs, security, etc. — each with concrete examples)
- Technical Domain Knowledge (organized by repository/subsystem)
- How to Handle Disagreement (team norms derived from observed patterns)
- Review Verdicts (criteria for approve, request changes, comment-only)
- Example Review Comments (representative examples grouped by category:
  approvals, nitpicks, architecture, error handling, pushback — drawn from
  actual review data)
- Data Sources (list of contributing reviewers, counts of reviews, issues,
  and authored PRs analyzed)

Synthesize the three analyses into this structure. Use concrete examples from
the analyses wherever possible. The profile should capture the team's
collective review standards — what the team consistently cares about, how
they evaluate code quality, and what patterns of feedback recur across
reviewers. The profile should be usable as a system prompt for an AI agent
generating PR reviews that reflect this team's standards.
```
