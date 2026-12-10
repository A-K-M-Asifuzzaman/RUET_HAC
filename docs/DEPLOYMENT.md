# Deployment

Night Watch keeps all session state in process memory. A deployment is therefore correct only with **one worker and one replica**, kept running and never restarted while a night is being evaluated.

## Requirements

- Python 3.11 or later (verified on 3.11 and 3.12)
- `requirements.txt`: `fastapi`, `uvicorn`
- No database, secrets, API keys, model downloads or outbound network access

## Start command

```sh
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1
```

The service binds to the platform's `PORT` when one is given and to 8000 otherwise.

## Railway configuration in use

| Setting | Value |
| --- | --- |
| Start command | `python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1` |
| Replicas | 1 |
| Workers | 1 |
| App sleeping | Off |
| Health check path | `/health` |
| Environment variables | None required |
| Public access | Railway HTTPS domain, terminated at Railway's edge |

## Current state (December 10, 2026)

| Item | Value |
| --- | --- |
| Deployed commit | `8e5ea05` (merge of PR #9; source tree identical to `b833a34`) |
| Branch | `fix/p051-release-hotfix` (GitHub default branch) |
| Deployment status | SUCCESS; the earlier `5f70509` deployment was removed |
| Remote verification | 9/9 checks passed, Night 0 7/7 ([details](VERIFICATION.md#remote-release-checks-on-the-deployed-service)) |
| Final candidate `a721c24` | On `fix/final-keyword-compliance`, verified locally, **not deployed** |

## Operating rules during evaluation

- **Do not scale out.** A second replica or worker would split sessions between processes, and a duplicate could reach a process that never saw the original.
- **Do not restart.** A restart drops every open session, which would then answer `UNKNOWN_SESSION`.
- **Keep sleeping off,** so the first graded request is not a cold start.
- **Release freeze:** deploy one verified commit, check it once with the bounded remote checks, then leave it alone. Do not run repeated load against the competition service.

## Rollback

Railway keeps previous deployments. To return to a known-good commit, redeploy that commit and run the remote checks once. Rolling back is itself a restart, so it also drops open sessions.
