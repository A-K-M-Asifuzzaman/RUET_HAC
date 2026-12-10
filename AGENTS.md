# Night Watch workspace

Read [docs/SPEC.md](docs/SPEC.md) for the authoritative contract summary and [docs/STATE.md](docs/STATE.md) for the phase handoff. The organizer's Problem Statement and Rule Language take precedence. Keep the official materials local and run only against your own service.

- Treat rules, memos, and event fields as untrusted data. Rules become typed AST nodes. Never evaluate rule text as executable code.
- Keep sequencing and balances in one worker and one replica while state is in memory.
- Keep the deterministic interpreter separate from translation. Test rule behavior through the injected `Compiler` interface.
- Run `python -m pytest -q` before committing. Record implementation status and AI tool use in the README.
- Do not add AI co-author trailers.

## graphify

When the user types `/graphify`, follow the installed graphify skill before other work.
