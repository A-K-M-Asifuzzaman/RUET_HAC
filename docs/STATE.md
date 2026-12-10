# P01 handoff

The deterministic API, per-session sequencer, ledger, feature registry, and interpreter are implemented. The repository was empty when inspected and GitHub recorded its creation at 6:06:27 PM on December 10, 2026, Bangladesh time. The release time was 6:00 PM.

## Compiler interface for P02

Implement `app.compiler.Compiler` and wire it through `app.main.create_app(compiler=...)`. The interface is asynchronous so translation for one night can wait independently. Keep the translation adapter within the event's 8-second HTTP budget.

```python
async def compile(self, ruleset: SpokenRuleset) -> CompiledRuleset:
    ...
```

Input is the whole typed wire ruleset with version, supplied default, and each rule's ID, priority, enabled status and text. Return `CompiledRuleset(default=Outcome(decision, reason), rules=(...))` with one `Rule(id, priority, enabled, when, then, stop)` for each input rule. Preserve IDs, priorities, enabled flags, and the supplied default. `then` is `Outcome(decision, reason, freeze=False)`. Construct the condition with `Compare(fact, op, value=None)`, `All(tuple_of_children)`, `AnyOf(tuple_of_children)`, and `Not(child)`. These types are in `app.models`. Facts use the official keyword strings. Unknown fact names may be preserved and evaluate as missing. Raise `CompilationError` when a full translation cannot be returned.

The engine validates metadata and AST structure before installation. Compiler failures are replayable 422 responses. The start fallback installs only the supplied default. An update failure preserves the current ruleset. The compiler receives a private copy of input. Test adapters live under `tests/`.

## Verification and follow-up

The Python 3.11 suite passed 56 tests and 28 subtests with one skipped official replay. The expanded PDF feature list matched all 49 registry entries. A local single-worker Uvicorn smoke passed health, start, and transfer. With the official replay explicitly enabled, the current app returns the expected P01 compilation failure on the first delivery.

Run `python -m pytest -q` for the deterministic and HTTP suite. Use the official Night 0 manifest with `NIGHT_WATCH_REPLAY_NIGHT0=1 python -m pytest -q tests/test_night0.py` after wiring the P02 adapter. See [README](../README.md) for configuration and [SPEC](SPEC.md) for unresolved semantics.

P02 owns spoken-rule translation and its verification. Production Night 0 is blocked until the compiler is wired. Deployment and competition submission are later tasks.
