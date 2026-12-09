# Contributing to Sentinel

Thank you for your interest in Sentinel. This project is pre-release, so the most useful contributions today are problem reports, design feedback and documentation fixes.

## Code of Conduct

Participation is governed by the [Code of Conduct](CODE_OF_CONDUCT.md). Report unacceptable behavior to the maintainer through the channels described there.

## Ways to contribute

### Bug reports

Open an issue with the bug report form. Include:

- What you expected and what happened instead.
- Exact steps to reproduce, in the smallest form you can manage.
- Environment: operating system, Python and Node versions, browser if relevant.
- Logs or a trace excerpt with secrets and personal data redacted.

Search existing issues before filing. Never include API keys, tokens or private data in an issue.

### Feature ideas

Open a discussion for early ideas, or a feature request issue once the idea is concrete. Describe the problem first (who is affected and what they cannot do today), then the proposed change.

### Documentation

Documentation fixes are always welcome, especially corrections where the docs overstate what exists. This project labels planned work explicitly; keep that convention.

### Code

Implementation has not started yet; the contribution guide will gain coding workflows as the first modules land. When it does, the standards below apply from the first pull request.

## Development standards

- **Test-driven development**: write a failing test first, implement the minimum to pass, then refactor. Pull requests without tests for new behavior will be sent back.
- **Coverage**: 80% or more for critical functionality once an implementation exists.
- **Conventional commits**: `feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`, `perf:`, `ci:`.
- **No secrets**: credentials come from environment variables or a keyring, never from files in the repository.
- **Input validation** at every boundary, immutable data by default, no silent error handling.

## Pull request process

1. Create a topic branch from `main`.
2. Make the change with tests.
3. Fill in the pull request template checklist.
4. The maintainer reviews. The author of a change is never its only reviewer.

## Questions

See [SUPPORT.md](SUPPORT.md).
