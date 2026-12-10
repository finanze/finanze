# Xcode Cloud

`ci_post_clone.sh` prepares the build on Xcode Cloud: it installs Node, pnpm, Go (the minor
in `native/tlsclient/go.mod`, like the GitHub builds) and Python, builds the native TLS client, the Pyodide assets and the web bundle, writes the
build metadata and the store version, and runs `cap sync ios`.

## Versions
- **App version** (what Finanze shows, and what its update and backup checks use) comes
  from `.github/scripts/build_metadata.py`, like the desktop builds:
  - a tag `v0.12.0` is a stable release, checked against `.bumpversion.toml`;
  - any other build is a preview: `next-0.12.0-devN-<sha>` (Next channel), or
    `prN-0.12.0-<sha>` for pull requests.
- **Store version** (`CFBundleShortVersionString`, only for Apple) is the release version
  with a two digit suffix glued to the patch, as in `.bumpversion.toml` and AltStore:
  - tag `v0.12.0`: `0.12.000` with scheme `App` (TestFlight, AltStore) and `0.12.001`
    with scheme `App (Store)` (App Store);
  - previews: the next patch of the latest tag (`0.12.100`), because Apple closes a
    version once it is approved. Set `IOS_BETA_VERSION` (for example `0.13.0`) on the
    beta workflow when the next release is a minor or major one.
- **Build number** is assigned by Xcode Cloud (one counter per product, shared by all
  workflows), so it never repeats.

## Workflows
- Scheme `App (Store)` builds the App Store flavor (`pnpm build:mobile:store`, no bank
  connections). Any other scheme builds the full flavor.
- Environment variables (mark them as secrets): `VITE_SUPABASE_URL`,
  `VITE_SUPABASE_PUBLISHABLE_KEY`, `VITE_GOOGLE_WEB_CLIENT_ID`, `VITE_GOOGLE_IOS_CLIENT_ID`,
  `VITE_BS_FRONTEND_DSN`, `VITE_BS_MOBILE_BACKEND_DSN`, `BETTER_STACK_API_TOKEN`,
  `BETTER_STACK_SOURCEMAP_ORG`, `BETTER_STACK_SOURCEMAP_PROJECT`,
  `BETTER_STACK_SOURCEMAP_URL`; optional `IOS_BETA_VERSION`.
- The script has to stay executable and next to `App.xcodeproj`, where Xcode Cloud looks
  for `ci_scripts`. It runs on macOS `/bin/bash` 3.2.
