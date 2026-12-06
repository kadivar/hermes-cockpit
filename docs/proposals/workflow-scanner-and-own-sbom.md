# A workflow scanner in the check, and the release's Python SBOM written by the repository

Status: proposed with its implementation, in one pull request. Merging it accepts the proposal.

## The wish

The repository's automation (`.github/workflows/`, `.github/dependabot.yml`) is held to the same standard as its code:
a change that leaks a token, restores a cache a release could be built from, or runs a fork's code with the
repository's own token fails the check, instead of waiting for someone to notice. And the release, the most sensitive
job, runs no third-party code it does not need.

Who else wants it: anyone who adopts or forks the project and runs its release workflow, and every contributor whose
pull request would otherwise change a workflow without a reviewer who knows these patterns by heart.

## What it adds

1. **`zizmor`, a tool that reads the code.** One new entry of the `dev` extra (`zizmor==1.33.1`, MIT, no Python
   dependency of its own), locked with its hashes in `requirements-dev.lock`, and one new step of `scripts/check`,
   `workflows`, between `typecheck` and `structure`. It runs offline (`zizmor --offline`): it reads the files, never
   the network. Like `lint` and `typecheck`, it is skipped where the tool is not installed and required in CI
   (`CHECK_WORKFLOWS=required`). A finding the design answers is suppressed on its own line, with the reason beside
   it; there is no list of suppressions elsewhere to drift.
2. **`scripts/sbom`, standard library only.** It writes the Python SBOM of a release (CycloneDX 1.5 JSON, the spec
   version `npm sbom` writes for the desktop's) from `requirements.lock`. It replaces a third-party action that
   installed its generator at release time with an unpinned `pip install` and no hashes, inside the release job.
   The same lock, version and `SOURCE_DATE_EPOCH` write the same file, byte for byte.

## The options weighed

- **Pinning the actions by commit** is already done, and stays: it is what makes a moved tag harmless.
- **`actionlint`** (a correctness linter for workflows) found nothing in the current workflows and is not a Python
  package: it would need a download outside the hashed locks. Left out; it can be proposed on its own if a mistake it
  catches ever lands.
- **`cyclonedx-bom`** (the generator the old action installed) would add about thirty packages to a lock, `lxml` and a
  schema-validation stack among them, to write a list of a dozen names and versions. The repository's own script
  writes the same document, and its output was checked against the CycloneDX 1.5 schema in strict mode.
- **Keeping `ossf/scorecard-action`.** It is the official way to run and publish the scorecard; its job holds only
  the permissions it needs and runs nothing else.

## What else the first run asked for

The scanner's first run on the current files found four things, all fixed in the same change: the CI checkout left
its token in `.git/config` (`persist-credentials: false`), both release jobs let `setup-node` restore a package cache
(`package-manager-cache: false`), and the updater proposed a version the day it was published (a seven-day
`cooldown`). The fourth, `workflow_run` in `respond.yml`, is the design: that workflow never checks out or runs the
code of the run it answers, which its own tests hold. It is suppressed on its line with that reason.
