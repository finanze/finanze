# Xcode Cloud

`ci_post_clone.sh` prepares the build on Xcode Cloud: it installs Node, pnpm, Go and
Python, builds the native TLS client, the Pyodide assets and the web bundle, runs
`cap sync ios`, sets the build number to `CI_BUILD_NUMBER` and the version from the tag.

- Version: a tag `v0.12.0` builds `0.12.000` with scheme `App` (full, TestFlight and AltStore)
  and `0.12.001` with scheme `App (Store)` (App Store). Builds without a tag (develop betas)
  take the version from `package.json`, with the full suffix `00`.

- Scheme `App (Store)` builds the App Store flavor (`pnpm build:mobile:store`, no bank
  connections). Any other scheme builds the full flavor.
- Workflow environment variables (mark them as secrets): `VITE_SUPABASE_URL`,
  `VITE_SUPABASE_PUBLISHABLE_KEY`, `VITE_GOOGLE_WEB_CLIENT_ID`, `VITE_GOOGLE_IOS_CLIENT_ID`, `VITE_BS_FRONTEND_DSN`,
  `VITE_BS_MOBILE_BACKEND_DSN`, `BETTER_STACK_API_TOKEN`, `BETTER_STACK_SOURCEMAP_ORG`,
  `BETTER_STACK_SOURCEMAP_PROJECT`, `BETTER_STACK_SOURCEMAP_URL`.
- The script has to stay executable and next to `App.xcodeproj`, where Xcode Cloud looks
  for `ci_scripts`.
