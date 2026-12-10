# P05.1 release handoff

The release candidate is the tip of `fix/p051-release-hotfix`, based on P05 audit commit `fcf5b7f086fa4692f829dad92cd955e394fbd592`. The compiler hotfix addresses historical grouping, unknown monetary facts, and amount-filtered counts. The banking engine and its documented rule aggregation choices remain intact.

Both frozen corpora matched exactly and semantically, with 249/249 P03 cases, 90/90 P05 cases, and zero compilation failures. The combined suite passed 531 tests and 287 subtests, with zero failures and zero skips on Python 3.11.14 and 3.12.6. Night 0 matched every graded field. All three synthetic nights and both security suites passed. The production HTTP preflight verified health, ruleset compilation, and transfer evaluation on a dynamic port. [P05.1 hotfix report](P051_HOTFIX.md)

## Authorized release procedure

1. Select the verified P05.1 commit explicitly in the hosting configuration. The private repository's default branch is still `feat/p01-deterministic-engine`. At verification it included the P05 audit but preceded the P05.1 hotfix. Update the default branch or merge the hotfix only with release authorization.
2. Confirm the organizer GitHub account can access the submitted repository, or obtain authorization to make the repository public.
3. Use Python 3.11 or 3.12, install `requirements.txt`, and run one worker and one replica with public HTTPS. Keep the service awake and avoid restarts throughout the evaluation. Verify hosted `GET /health` and a synthetic `POST /decide` before submission.

```sh
python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1
```

The runtime needs no external credentials. Native Python is the verified deployment path.
