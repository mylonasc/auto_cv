# Safe backend tests

Run from the repository root with Python 3.12 or newer:

```sh
python -m pip install -e '.[test]'
python -m pytest -q
```

With the existing environment, use `.venv/bin/python -m pytest -q`. Default
discovery is restricted to `tests/`; research and scripts are not collected.

## Isolation guarantees

- `conftest.py` overrides `AUTO_CV_DATA_ROOT` **before collection** as defense
  for path defaults and CLI tests, even if a developer exports it before pytest.
  Application imports no longer initialize stores; a guarded subprocess probe
  verifies import/factory construction without runtime reads or filesystem writes.
- Every test receives fresh temporary directories, job/config stores, and cache.
  Relative processing files are written inside a per-test temporary CWD.
- Structured-output model calls are deterministic fakes. Production prompts,
  LangChain composition, Pydantic validation, filtering, and API handlers run.
- PDF generation is faked only at the LaTeX process boundary. Template expansion
  still runs; fake PDF files are placeholders, not evidence of successful TeX
  compilation.
- Network connects and subprocess launches fail immediately. Never remove these
  guards just to make a unit test pass. Use an explicit dependency fake instead.
- Tests inject fresh repositories/application services into the real app factory;
  no process-global application store aliases are rebound. New storage consumers
  must accept injected paths/repositories; never point tests at normal data.
- The import-only subprocess probe captures the interpreter launcher before the
  per-test guards and installs its own filesystem/network/process audit guards.
  This exception does not authorize model/PDF or live integration subprocesses.
- `test_packages.py` applies the same guarded exception to installed entry-point
  probes from unrelated directories, without `PYTHONPATH`. Install the checkout
  first; these tests verify real distribution metadata, not injected import paths.

Known defects are strict expected failures linked to their owning RFK issue. They
assert intended behavior against production code. When a fix produces an XPASS,
remove the marker in the same change, rather than weakening the assertion.

## Isolated browser checks for CV editing

From `frontend/auto-cv-customizer`, run `npm run test:cv`. This uses its own Vite
server on port 5187 and mocks **all** browser API requests. Unexpected API or
external requests are rejected, so these checks cannot reach your backend data.
They cover preview, visual, and JSON editing with canonical metadata/template
preservation; backend tests independently validate real persistence and migration.
An installed Playwright Chromium browser is required (explicit setup if needed:
`npx playwright install chromium`). The separate legacy `test:e2e` suite is not
API-isolated and is not part of this offline validation command.

The same isolated command includes `workflow.spec.ts`: fake SSE, tab/template
navigation, active versus viewed jobs, posting previews, job-specific drafts,
late load/save responses, save-error rendering prevention and explicit export
identity. Pure reducer/monitor coverage runs with `npm run test:unit`.

## Transport and mapping contracts

Run `.venv/bin/python -B -m tools.generate_api_types --check` from the root to
check that frontend transport types match the authoritative backend schemas.
`npm run test:unit` from the frontend type-checks and runs pure mapping tests
with Node's built-in runner (verified with Node 24). Shared fixtures are also
validated by the real backend HTTP/SSE serializers. See `docs/API_CONTRACTS.md`.

## Opt-in live integration smoke check

Live provider/LaTeX checks are **not** part of the pytest suite. After explicitly
configuring a provider and installing XeLaTeX, run the CLI manually with the
documented arguments in the root README. Use a fresh scratch directory for both
`AUTO_CV_DATA_ROOT` and `--output-dir`, and a read-only source CV input. For example
(substitute the configured model names):

```sh
scratch=$(mktemp -d /tmp/opencode/auto-cv-live.XXXXXX)
AUTO_CV_DATA_ROOT="$scratch/runtime" auto-cv \
  --candidate-json data/cv_section_data/charilaos_mylonas/master.json \
  --job-posting job_post.txt \
  --output-dir "$scratch/output" \
  --analysis-provider ollama --analysis-model llama3.1:latest \
  --authoring-provider ollama --authoring-model llama3.1:latest \
  --cover-letter-provider ollama --cover-letter-model llama3.1:latest \
  --skip-cover-letter
```

Use another existing scratch parent if `/tmp/opencode` is unavailable. This is an
explicitly networked/manual check: inspect generated PDFs and logs; do not infer
correct rendering from placeholder PDFs in unit tests. The CLI refuses to replace
an existing output directory; choose a fresh path. See `docs/PIPELINE.md` for
shared defaults, effective configuration and entry-point semantics.

## Opt-in render-quality visual checks

`visual_tests/` (repo root, outside `tests/`) compiles synthetic CVs with the
real XeLaTeX toolchain and inspects them with poppler. It is never collected by
the default suite and `tests/conftest.py` guards do not apply there. Requires
XeLaTeX and `poppler-utils` (`pdftotext`, `pdftoppm`); it fails loudly if they
are missing. Only synthetic content and temporary storage:

```sh
mkdir -p /tmp/opencode
datastore=$(mktemp -d /tmp/opencode/auto_cv_visual.XXXXXX)
AUTO_CV_DATA_ROOT="$datastore" .venv/bin/python -m pytest -q visual_tests/
```

Review artifacts (PDF, page PNGs, transcript, `quality.json`) are left under
`$datastore/visual/<starter>/<legacy-or-composed>/`. Both rendering paths are
checked over the entire PDF, including the gap from the last education detail
to the Technical Strengths heading. These are functional render/overlap checks with
human-review images, not pixel-perfect visual acceptance. Template rendering
work is not complete until this suite is green: the overlap scan and the
structured/legacy word-parity check have caught entry collisions and table
restructures that unit tests cannot see. CI runs the same suite in the
`visual` job.

`npm run test:visual` (from `frontend/auto-cv-customizer`) owns a real backend
on `127.0.0.1:8019` and a Vite server on `127.0.0.1:5189`; do **not** start a
normal backend for it. `visual_tests.browser_backend` creates a temporary data
root, seeds synthetic completed jobs, forbids model construction, and cleans up
only its own temporary files at shutdown. Existing servers are never reused;
a busy test port fails the run. It uses the root `.venv/bin/python` if present,
otherwise `python`; override with `AUTO_CV_VISUAL_PYTHON` if needed.

Chromium loads both Studio starters and renders short and multipage legacy CVs
from History → working copy → Render → Preview, using the real HTTP, artifact
and XeLaTeX paths. The tests check the PDF's Education/Technical Strengths gap
and inspect rasterized output in Chromium, retaining PDFs, page PNGs, browser
screenshots, and boundary geometry in `test-results/visual/` for review. This
suite also runs in CI's `visual` job with uploaded review artifacts. It is not
part of `test:cv`, which stays fully API-mocked.
