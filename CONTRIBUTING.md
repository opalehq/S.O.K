# Contributing to S.O.K

Thank you for helping! Bugs, ideas and pull requests are welcome. The full guide is in the developer
documentation: [docs/contributing.md](docs/contributing.md), also published with the rest of the
developer documentation (see [docs/](docs/)).

## Before coding

- **A bug**: open an [issue](https://github.com/opalehq/S.O.K/issues/new/choose) with the "Bug"
  form: the version, your system, the steps and the end of `sok.log`. Remove your API keys and
  private links.
- **An idea or a feature you want to build**: open an issue with the "Idea" form first, so we agree
  on the approach before you spend time on it. Issues labelled `good first issue` or `help wanted`
  are a good place to start.
- **A translation**: the texts of the desktop app and of S.O.K Server are in the eight files of
  `src/sok/resources/i18n/`; see [Translations](docs/guides/translations.md).
- **A security flaw**: never in a public issue, see [SECURITY.md](SECURITY.md).

## The essentials

- **Setup:** Python 3.13 and [uv](https://docs.astral.sh/uv/), then `uv sync --extra dev` and
  `uv run sok`. See [docs/getting-started/setup.md](docs/getting-started/setup.md).
- **Branches:** start from `develop`, one branch per change (`feat/…`, `fix/…`, `docs/…`), and open
  the pull request against `develop`.
- **Commits:** [Conventional Commits](https://www.conventionalcommits.org). Scopes are optional but
  must come from the list in `.commitlintrc.json` (`ui`, `core`, `apis`, `file-ops`, `i18n`,
  `macos`, `windows`, `linux`…); the `lint` check rejects the others.
- **Checks:** the CI runs ruff (lint and format), `tools/verify_i18n.py`, mypy, ty and pytest. The
  commands are in the [contributing guide](docs/contributing.md#checks).
- **Texts:** every text shown to the user goes through `tr()` and is added to the eight files of
  `src/sok/resources/i18n/`.
- **Docs:** a change updates the developer docs in `docs/` in the same pull request.

## How the project is run

Who reviews and merges, how a version is planned and how to become a member of the organisation:
[GOVERNANCE.md](https://github.com/opalehq/.github/blob/main/GOVERNANCE.md). Everyone follows the
[Code of Conduct](https://github.com/opalehq/.github/blob/main/CODE_OF_CONDUCT.md).

By contributing, you agree that your code is published under the MIT license.
