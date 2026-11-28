# Instructions for coding agents

Read [CONTRIBUTING.md](CONTRIBUTING.md) before making changes.

- This is the MacBox launcher successor, with an external Halfwave runtime.
  Do not restore the old XCL engine or modify the pinned Halfwave source.
- Do only the requested work. Keep changes small and follow existing patterns.
- Preserve user saves, caches, dependency directories and uncommitted work.
  Never use reset/clean to make an external source checkout match its pin.
- Keep user input as separate process arguments; preserve explicit empty
  environment values where the upstream interface assigns them meaning.
- Add behavior tests for new logic and regression tests for bugs. Run
  `python3 -m unittest discover -s tests -v` and shell syntax checks as applicable.
- Report exact commands and actual results. Wrapper tests, builds, GPU tests and
  gameplay are different evidence; report skips and untested work plainly.
- Never commit game assets, extracted tables, proprietary runtimes, credentials,
  personal logs or prebuilt engine binaries.
- New wrapper code is GPL-3.0-or-later. Historical MacBox code retains its earlier
  terms. Preserve provenance; do not treat a package license as covering files
  explicitly excluded by the upstream asset policy.
- Commit, push or post externally only when the user asks in this session.
  Name the tool and exact model in AI-use disclosures; do not guess the model.
