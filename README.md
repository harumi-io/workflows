# harumi-io/workflows

Public reusable GitHub Actions workflows shared across Harumi repositories.

This repo is public on purpose: GitHub forbids a public repository from calling a reusable workflow
in a private one, and `harumi-cli` is public. Nothing here is secret. Credentials come from the
caller's OIDC token and `secrets`.

## Gemini Helium PR review

`.github/workflows/claude-code-review.yml` reviews a pull request's patch with Gemini Helium on
Harumi's Vertex AI project. The path is retained for the GitHub Workload Identity Federation grant.
Callers supply their own review criteria. The workflow posts one regular PR comment; the model has
no access to GitHub credentials and sees only the bounded patch and recent discussion.

```yaml
name: Gemini Helium PR Review

on:
  pull_request:
    types: [opened, synchronize, ready_for_review, reopened]

jobs:
  code-review:
    permissions:
      contents: read
      pull-requests: write
      id-token: write
    uses: harumi-io/workflows/.github/workflows/claude-code-review.yml@<commit-sha>
    with:
      prompt_full: |
        ...
      prompt_simple: |
        ...
```

Pin a commit SHA, never `@main`: a bad edit here would otherwise reach every repo at once. Bump
the pin per repo like a dependency upgrade. Inputs and their defaults are documented in the workflow.

`python3 scripts/check-review-prompt.py` checks first and follow-up review behavior; CI runs it.

### Changing it

The Bedrock reviewer remains available at old SHA pins. Upgrade callers deliberately. Gemini uses
keyless Vertex authentication, and an authentication or model error fails the review without falling
back to another provider.

## Undraft when green

`.github/workflows/undraft-when-green.yml` marks a draft PR ready for review once the caller's CI has
passed, which starts the review bot and the board sync. Call it as the last job of a repo's main CI
workflow, after the job that gates the rest:

```yaml
undraft:
  needs: [verify]
  if: github.event_name == 'pull_request' && github.event.pull_request.draft
  permissions: {}
  uses: harumi-io/workflows/.github/workflows/undraft-when-green.yml@v1
  secrets:
    token: ${{ secrets.UNDRAFT_TOKEN }}
```

It is opt-in: a PR is only undrafted when it carries the `ready-when-green` label, so a draft goes
ready when its author says the work is complete, not on its first green push. Add the label before
the final push, or add it later and re-run just the `undraft` job (the label is read from the live PR).

`UNDRAFT_TOKEN` is a fine-grained PAT (Pull requests: write, Contents: write, Metadata: read), not
`GITHUB_TOKEN`: a ready event made with `GITHUB_TOKEN` starts no other workflow, so the review bot
would never run. GitHub also refuses the ready mutation without Contents write. The job only
undrafts PRs authored by the token's owner, from a branch in the same repo, skips when a newer
commit has landed, and does nothing (with a notice) when the secret is missing, so it never fails CI.
