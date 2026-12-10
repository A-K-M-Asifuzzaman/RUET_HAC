# Night Watch

Deterministic banking and rule execution for RUET Byte City AI Hackathon, Mission 01.

## Setup

Python 3.11 or later.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
```

## Local service

```sh
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
curl -fsS http://127.0.0.1:8000/health
```

Run one worker and one replica. Each worker has its own in-memory session state, which is lost on restart. `POST /decide` accepts every event type.

## Verification

```sh
python -m pytest -q
```

The Night 0 replay sends HTTP requests through ASGI and uses the practice file's concurrent wave order. Once the production compiler is integrated, place the organizer's JSON at `Night_Watch_Night_0.json` or set `NIGHT_WATCH_NIGHT0_PATH`. Run the replay with the following command.

```sh
NIGHT_WATCH_REPLAY_NIGHT0=1 python -m pytest -q tests/test_night0.py
```

Set `NIGHT_WATCH_ASGI_APP=module:app` if the compiler is wired into a separate ASGI entry point.

## Architecture and status

`main` handles HTTP and `validation` projects the wire fields. `session` sequences each night and caches replies. `ledger` applies banking effects, `features` reads the current event and history, and `rules` evaluates the typed AST. The compiler boundary and failure behavior live in `compiler`.

P01 includes deterministic execution and executable verification. The default compiler accepts empty rulesets and returns the official compilation failure for spoken rules. Full Night 0 requires the P02 compiler. See [the specification](docs/SPEC.md) and [compiler handoff](docs/STATE.md).

AI tools used so far include OpenAI Codex for specification analysis, implementation, and tests.
