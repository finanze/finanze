# Agent Instructions

These instructions apply to the entire repository. All paths are relative to the repository root.

## General Rules

- Never add README files or other documentation unless requested.
- Keep imports at the top of the file, except when a specific case requires avoiding non-mobile imports or similar compatibility issues.
- Add comments only when strictly necessary to explain complex or non-obvious logic. Avoid unnecessary one-line comments and remove commented-out code before submitting changes.
- Never launch the backend or frontend for preview; the user does that themselves.
- Keep performance in mind: this is a local, self-hosted application that also runs on mobile through Pyodide and Capacitor. Extra requests and queries can have a significant impact.
- Use the `finanze` pyenv environment for Python work: `pyenv activate finanze`.
- Pull request titles follow the same Conventional Commits naming as commits (`type(scope): lowercase description`), for example `feat: allow configuring manual asset price refresh intervals`.

## Testing

- When adding or updating use cases and infrastructure adapters, add tests under `tests/`.
- Use unit tests and integration tests; integration tests should cover full flows.
- End-to-end tests under `e2e/standard/` cover the full application, including the frontend.
- Consider adding an e2e test for a substantial new feature, and always check whether existing e2e tests need updating when behavior changes.
- E2e tests should cover successful and failing flows. Avoid `goto` and page refreshes; exercise navigation through user interactions.
- Do not add e2e tests for every small change or minor cosmetic UI detail.
- After changing the frontend, always check that there are no code errors.

## Architecture

Follow Hexagonal Architecture, also known as Ports and Adapters:

1. **Domain Layer**: Defines domain entities and business use cases. It is independent of all other layers.
2. **Application Layer**: Defines ports and implements application use cases that orchestrate domain entities and ports. It depends on the Domain Layer.
3. **Infrastructure Layer**: Implements application ports, including repositories, external API clients, file access, and other infrastructure concerns. It depends on the Application Layer and may also depend on the Domain Layer.

## Backend and Shared Python

- Controllers in `finanze/infrastructure/controller/routes/` contain no business logic. They only handle HTTP requests, validate input, and call the application layer. Each endpoint has its own file, and controllers use those routes.
- Application components are instantiated in `finanze/server.py`.
- A use case must never call another use case.
- Never use floats; use Dezimal for decimal values. Integers are only allowed for counts and basic arithmetic operations.
- Entities have UUID identifiers.
- Datetimes must always be timezone-aware, using the local timezone.
- Use `pydantic` for class validation and serialization, generally with the `@dataclass` decorator.
- Database migrations live under `finanze/infrastructure/repository/db/versions/` and are registered in `finanze/infrastructure/repository/db/version_registry.py`.
- Define domain exceptions under `finanze/domain/exception/`.
- Use `transaction_handler_port` when a use case needs atomic operations and rollback on failure. Transactions are not always necessary; begin atomic modifications after the required reads.

## Frontend

The Electron and mobile application source lives under `frontend/`, with the application rooted at `frontend/app/`.

- Use `pnpm` as the package manager, not `npm` or `yarn`.
- Use the existing i18n system for all UI strings. Never hardcode UI text or use fallback strings; fix such cases when encountered. English and Spanish translations live under `frontend/app/src/i18n/locales/`.
- Types live under `frontend/app/src/types/`.
- The frontend uses React and TypeScript. Components live under `frontend/app/src/components/`, with shared UI primitives under `frontend/app/src/components/ui/`.
- Support both light and dark themes.
- Use Tailwind.

### Mobile Compatibility

- The mobile app uses Capacitor and Pyodide to bundle the Python backend. Prefer the existing backend HTTP API, which is already tested for mobile compatibility.
- Mobile-specific Python code lives under `frontend/app/src/python/`. When working on frontend Python, limit changes to that directory; the shared backend lives outside the frontend.
- Do not modify code under `frontend/app/android/` or `frontend/app/ios/`, except for native plugins written in Swift or Kotlin when necessary.
- When changing `finanze/server.py`, keep `frontend/app/src/python/finanze/app_core.py` or `frontend/app/src/python/finanze/app_deferred.py` in sync as appropriate.
- Keep the Pyodide core as lightweight as possible, ideally untouched. Prefer deferred initialization for code that can load after the user can begin logging in and using the app.
- Keep mobile routes in `frontend/app/src/python/finanze/mobile_routes.py` in sync with all endpoint changes.
- Staged Pyodide requirements live in `frontend/app/requirements-*.txt`. Keep core dependencies minimal and place other dependencies in the appropriate loading stage.
- Packages available at https://pyodide.org/en/latest/usage/packages-in-pyodide.html belong in the matching `requirements-pyodide-*.txt` file, since they are built specially for Pyodide. Compatible pure-Python packages belong in the corresponding `requirements-*.txt` file without the `pyodide-` prefix.

#### Dataclass Code Compiled at Build Time

Python generates and compiles the methods of every `@dataclass` when the module is imported, which is slow on a phone. `pnpm build:python` runs `frontend/app/scripts/save-dataclass-code.mjs`, which starts both workers in Node against an empty fake phone, saves that code already compiled, and starts them again to check that nothing is left to compile. `frontend/app/src/python/dataclass_code.py` uses it on the phone and compiles as usual whatever is missing.

- Adding or changing classes needs nothing: the code is generated again in every build and is never committed.
- The build fails if a worker does not start in Node or still compiles a dataclass. Fix the cause and do not relax the check: on the phone the app would work the same, only slower, so nobody would notice.
- When adding a loading stage or bundle, update `frontend/app/src/lib/pyodide/worker/stageBundles.json` and `WORKERS` in the script. The startup must keep working when the phone has no data and answers `null` to everything.

When updating Python, Pyodide or Pydantic:

- Change the Pyodide version in both `frontend/app/package.json` and `frontend/app/scripts/sync-pyodide.mjs` (the build stops if they differ), and keep the Python of `.github/workflows/ci.yml` on the same minor version, as its tests check these internals.
- Read `dataclasses.py` of the new Python version. `dataclass_code.py` relies on it running the generated text with a plain `exec(text, globals, locals)`, using `inspect.signature` only for the default docstring, and ignoring a `TypeError` there. It also relies on Pydantic building on the standard `dataclasses` and honoring `PYDANTIC_DISABLE_PLUGINS`.
- Run `pnpm install:pyodide`, `pnpm build:mobile`, `tests/unit/mobile/test_dataclass_code.py` and `frontend/app/test/lib/pyodide/dataclassCode.test.ts`, and check that the Mobile E2E workflow passes.
- If it cannot be adapted, remove it instead of patching more internals: the step in `bundle-python.js`, the module, its two lines in `pyodideWorker.ts` and its tests. The login took about 1.4 s longer without it on a slow Android phone.
