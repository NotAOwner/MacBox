# Contributing to MacBox

MacBox is a small launcher around pinned, external Halfwave source. Keep its
runtime code and launch scripts unchanged. Engine changes belong upstream; a new
runtime pin is a separate, explicit change with its own validation and attribution.

## Scope

- One logical change at a time. Aim for fewer than 400 authored changed lines;
  separate large mechanical migrations from new behavior.
- Follow the existing Python standard-library implementation. Add dependencies
  only when necessary and with a compatible license.
- Keep paths, command arguments and environment overrides intact. Do not invoke a
  shell to interpret user input.
- Preserve user state and existing installations. Setup must not silently reset a
  modified source checkout or replace saves.
- Do not add game data, extracted tables, SDK files, proprietary runtimes,
  credentials, personal logs or prebuilt engine binaries to the repository.

## Validation

Run the wrapper checks before submitting:

```sh
python3 -m unittest discover -s tests -v
bash -n macbox
bash -n "Play MacBox.command"
```

Changed logic needs a test of its observable behavior. A bug fix should include a
test that fails without it. Docs-only changes need no new tests.

For engine or launch validation, record the exact engine SHA, Mac chip and memory,
macOS, Wine and D3DMetal versions, Rust toolchain, commands, configuration and actual
results. Separate wrapper tests, native engine tests, Wine/GPU tests and gameplay.
Report passed, failed, ignored and skipped counts as produced by the tools. A build
or a skipped GPU test is not gameplay coverage.

## Licenses and provenance

New MacBox code is GPL-3.0-or-later. Preserve notices for anything reused and record
its source revision and license in `THIRD_PARTY.md`. Historical XCL-based MacBox
commits retain their own license terms; do not copy their GPL-2.0-only code into the
successor without an applicable compatible grant.

Halfwave's repository license explicitly excludes its BCPack table file. Do not
vendor that file or publish engine/runtime bundles as part of this project.
External downloads are not a statement that every component is cleared for
redistribution. Do not add restrictive terms to recipients' GPL rights.

## Pull requests and commits

Use the pull request template. Explain the concrete behavior changed, validation
actually performed and what remains untested. Disclose AI use with the tool, exact
model and work performed; if the model is unknown, say so.

Commit subjects use an area and an outcome, such as
`Launcher: preserve an empty environment override`. Keep commits focused and
passing their applicable checks. Agents must not commit, push or post externally
unless the user requests those actions in the current session.
