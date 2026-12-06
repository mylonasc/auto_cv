# Packages, startup and verification (RFK-10)

## Supported installation and commands

Use Python 3.12+ and Node 24. From the checkout root:

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[test]'
auto-cv --help
auto-cv-types --check
python -m uvicorn server_application.backend.main:app --host 0.0.0.0 --port 8005
```

`auto-cv-api` starts the same ASGI target. `python -m tools.autocv` and
`python -m tools.generate_api_types` are equivalent module adapters.
Telemetry is optional: install `-e '.[telemetry]'`, then use `auto-cv-otel` or
`python -m tools.autocv_otel`. Exporters are constructed only during explicit
telemetry execution and are flushed/shut down in `finally`.

The supported deployment is an **editable application checkout**, including its
config/templates/assets. No claim is made that a standalone wheel relocates or
embeds candidate/runtime assets. Installed commands work from an unrelated CWD
without `PYTHONPATH` or backend import aliases. Direct script filenames remain
convenient only after installation; the old `tools/autocv-otel.py` filename delegates
to the installed module. The former `uvicorn main:app` from inside the backend
directory is replaced by the canonical package target above, not retained through
another `sys.path` hack.

## Responsibility map

| Module/package | Responsibility |
| --- | --- |
| `src.domain`, `src.analysis` | Canonical content and immutable analysis/selection/metrics |
| `src.posting`, `src.scoring` | Posting extraction/provenance and CV scoring/prompt contracts |
| `src.cache` | Validated, explicitly owned scoring cache and identity |
| `src.documents`, `src.rendering` | Selected document adapters and checked LaTeX subprocess boundary |
| `src.cover_letter` | Existing CLI-only cover-letter drafting/template adapter |
| `src.pipeline`, `src.config`, `src.artifacts` | Shared application stages, effective settings and artifact convention |
| `src.cv_storage`, `src.storage`, `src.paths` | Recoverable content adaptation, atomic writes and pure path rules |
| `server_application.backend` | App factory, concrete repositories, services, runner and HTTP adapters |
| `tools` | Installed CLI, telemetry and schema generation commands |
| `frontend/auto-cv-customizer` | Active React/Vite client; see FRONTEND_COMPONENTS.md |

`src.utils` and `src.utils_cross_analysis` retain public class/prompt imports as
aliases to these implementations, not duplicate pipelines. New code imports the
focused modules. Private test substitution moved from `src.utils._latex_to_pdf`
to `src.rendering.latex_to_pdf`; compatibility imports are tested for identity.
Historical notebooks/scaffolds remain retained research, not supported entry
points requiring their old CWD/path modifications to remain active production code.

## Paths and dependencies

`CV_CUSTOMIZER_ROOT` defaults to the installed checkout; overrides must be
absolute (or `~`-expanded absolute) paths. `AUTO_CV_DATA_ROOT` defaults to its
`data/`; a relative override is resolved against that checkout, never the process
CWD. HTTP repositories, CLI assets, templates and cache use these same rules.
User-supplied relative CLI input/output paths deliberately remain caller-relative.
Legacy Google key-file configuration resolves relative paths against the checkout.
A fresh checkout ships no runtime `data/` contents; the first request for a
missing `master` CV version seeds it deterministically from the tracked
`assets/initial_master.json` snapshot (atomic write, logged, never
overwriting). Other versions still 404. Managed template packages stay
user-created: the two shipped starters are always importable from the
checkout assets, and the static registry supports both legacy IDs.

`requirements.txt` is the sole runtime dependency source and is read by
`pyproject.toml`. `requirements-test-extra.txt` and `requirements-otel-extra.txt`
define optional extras; their convenience wrapper files include the same runtime
list. Backend requirements now delegate to the root list rather than maintaining
a divergent copy. Editable installation is still necessary for installed command
checks. Versions are not a frozen lockfile; the verified Python/Node versions and
commands are specified, not bit-for-bit build reproducibility across future indexes.

Docker installs the same root runtime dependencies and editable package, keeps
`WORKDIR /app`, and uses the same canonical ASGI target with explicit checkout/data
environment variables. The frontend build uses Node 24. `.dockerignore` now permits
active templates/classes (previously excluded) while keeping runtime data, candidate
JSON, credentials and historical generated candidate outputs out of image context.
Compose mounts the retained local data/assets; no filesystem migration/deletion is
performed by these context filters. See LEGACY_INVENTORY.md for retention decisions.

## Deterministic checks

```sh
python -m pytest -q
python -B -m tools.generate_api_types --check
python -m pip check
docker compose config --quiet
cd frontend/auto-cv-customizer
npm install
npx playwright install chromium
npm run test:unit
npm run test:cv
npm run build
npm run lint
```

The backend suite is offline and isolated from user data. It exercises the real
API/CLI/persistence/document paths with fake model and PDF boundaries, and guarded
subprocess probes verify installed command imports from unrelated directories.
They forbid network/process calls and runtime reads/writes inside the probe.
`test:cv` intercepts every API/external request; do not replace it with the old
live-backend `test:e2e` suite against normal data. CI defines the same checks in
`.github/workflows/verify.yml` (pinned to `ubuntu-24.04`, which the Playwright
1.59.1 Chromium build supports; `ubuntu-latest` has moved to 26.04 and fails
browser installation); local checks are not evidence of a remote CI run.

Live providers, real XeLaTeX, exporter delivery and building/running Docker images
are separate explicit integration checks. This refactor verified Compose syntax
and startup/dependency contracts, not successful image construction or rendering
quality. Follow the isolated opt-in smoke instructions in `tests/README.md` for
provider/TeX checks. Deployment trust/security hardening remains technical debt #16.
