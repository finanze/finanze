# Xcode Cloud

`ci_post_clone.sh` prepares the build on Xcode Cloud: it installs Node, pnpm, Go (the minor
in `native/tlsclient/go.mod`, like the GitHub builds) and Python, builds the native TLS client, the Pyodide assets and the web bundle, writes the
build metadata and the store version, and runs `cap sync ios`. The Homebrew toolchain is installed one
download at a time and retried once, because parallel downloads of a shared dependency can race.

## Versions
- **App version** (what Finanze shows, and what its update and backup checks use) comes
  from `.github/scripts/build_metadata.py`, like the desktop builds:
  - a `release/X.Y.Z` branch (made by "Create Release") or a `vX.Y.Z` tag is a stable
    release, checked against `.bumpversion.toml`;
  - any other build is a preview: `next-0.12.0-devN-<sha>` (Next channel), or
    `prN-0.12.0-<sha>` for pull requests.
- **Store version** (`CFBundleShortVersionString`, only for Apple) is a release version
  with a two digit suffix glued to the patch, as in `.bumpversion.toml` and AltStore:
  `00` with scheme `App` (TestFlight, AltStore), `01` with scheme `App (Store)` (App
  Store). Apple closes a version once it is approved, so:
  - `release/0.13.0`: `0.13.000` and `0.13.001`;
  - `early/major` or `early/minor` (made by the "iOS Early Build" GitHub workflow): an
    early build of the coming release, to get its TestFlight review approved ahead of
    time. From `v0.12.0`: `early/minor` is `0.13.000`, `early/major` `1.0.000`. A patch
    release needs none: Full Next already builds and reviews that version;
  - anything else: `IOS_BETA_VERSION` if set on the workflow, otherwise the next patch
    of the latest tag (`0.12.100`).
- **Build number** is assigned by Xcode Cloud (one counter per product, shared by all
  workflows), so it never repeats and never restarts.

## Workflows
- **Full** (scheme `App`): starts on every push to `release/*` and `early/*`;
  any other branch fails at once, so it never uploads a guessed version. Its TestFlight
  post-action sends builds to the external group Buffer, which has no real testers:
  that gets each build through Beta App Review before the release.
- **Store** (scheme `App (Store)`, no bank connections): starts on every push to
  `release/*`. Nothing is submitted automatically.
- **Full Next**: every push to `develop`, to the Next testers.
- **On Demand Internal Testing**: by hand on any branch, internal testers only.
- Releases are not built from the tag anymore: the release branch builds are the ones
  that get notarized and published when the release PR is merged.
- Environment variables (mark them as secrets): `VITE_SUPABASE_URL`,
  `VITE_SUPABASE_PUBLISHABLE_KEY`, `VITE_GOOGLE_WEB_CLIENT_ID`, `VITE_GOOGLE_IOS_CLIENT_ID`,
  `VITE_BS_FRONTEND_DSN`, `VITE_BS_MOBILE_BACKEND_DSN`, `BETTER_STACK_API_TOKEN`,
  `BETTER_STACK_SOURCEMAP_ORG`, `BETTER_STACK_SOURCEMAP_PROJECT`,
  `BETTER_STACK_SOURCEMAP_URL`; optional `IOS_BETA_VERSION`.
- The script has to stay executable and next to `App.xcodeproj`, where Xcode Cloud looks
  for `ci_scripts`. It runs on macOS `/bin/bash` 3.2.
