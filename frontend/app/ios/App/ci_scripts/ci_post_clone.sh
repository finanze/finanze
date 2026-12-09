#!/bin/bash
# Xcode Cloud: runs right after the repository is cloned, before Xcode resolves
# packages and builds. Xcode Cloud only ships Xcode, so everything the web app,
# the bundled Python and the native TLS client need is installed here.
#
# Environment variables of the workflow (Xcode Cloud > Environment) are read by
# the frontend build exactly as in GitHub Actions: VITE_SUPABASE_URL,
# VITE_SUPABASE_PUBLISHABLE_KEY, VITE_GOOGLE_WEB_CLIENT_ID, VITE_GOOGLE_IOS_CLIENT_ID,
# VITE_BS_FRONTEND_DSN,
# VITE_BS_MOBILE_BACKEND_DSN and the BETTER_STACK_* ones. Mark them as secrets.
set -euo pipefail

APP_DIR="$CI_PRIMARY_REPOSITORY_PATH/frontend/app"
IOS_PROJECT="$APP_DIR/ios/App/App.xcodeproj/project.pbxproj"

log() { echo "=== $* ==="; }

if [[ -x /opt/homebrew/bin/brew ]]; then
    eval "$(/opt/homebrew/bin/brew shellenv)"
fi
export HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_NO_INSTALL_CLEANUP=1 HOMEBREW_NO_ENV_HINTS=1

NODE_MAJOR="$(tr -d 'v\n ' < "$APP_DIR/.nvmrc")"
PNPM_VERSION="$(sed -n 's/.*"packageManager": "pnpm@\([^"]*\)".*/\1/p' "$APP_DIR/package.json")"

log "Installing toolchain (node@$NODE_MAJOR, go, python@3.14, pnpm@$PNPM_VERSION)"
brew install "node@$NODE_MAJOR" go python@3.14
export PATH="$(brew --prefix "node@$NODE_MAJOR")/bin:$(brew --prefix python@3.14)/libexec/bin:$PATH"
npm install -g --prefix "$HOME/.npm-global" "pnpm@$PNPM_VERSION"
export PATH="$HOME/.npm-global/bin:$PATH"

log "Python build dependencies"
python3 -m venv "$HOME/finanze-venv"
export VIRTUAL_ENV="$HOME/finanze-venv"
export PATH="$VIRTUAL_ENV/bin:$PATH"
pip install --quiet python-minifier

cd "$APP_DIR"
log "Frontend dependencies"
pnpm install --frozen-lockfile

log "Native TLS client (iOS)"
bash native/tlsclient/build.sh --platform ios
bash native/tlsclient/install.sh

log "Pyodide and Python wheels"
pnpm install:pyodide

# The "App (Store)" scheme is the App Store flavor, which leaves out the bank
# connections (same as build:mobile:store for Android). Any other scheme gets the
# full build.
if [[ "${CI_XCODE_SCHEME:-}" == *Store* ]]; then
    log "Web assets (store flavor)"
    pnpm build:mobile:store
else
    log "Web assets (full flavor)"
    pnpm build:mobile
fi

log "Capacitor sync"
pnpm exec cap sync ios

# App Store Connect rejects an upload whose build number was already used for
# that version, so it follows the workflow's build counter.
if [[ -n "${CI_BUILD_NUMBER:-}" ]]; then
    log "Build number $CI_BUILD_NUMBER"
    sed -i '' "s/CURRENT_PROJECT_VERSION = [0-9]*;/CURRENT_PROJECT_VERSION = $CI_BUILD_NUMBER;/" "$IOS_PROJECT"
    grep -c "CURRENT_PROJECT_VERSION = $CI_BUILD_NUMBER;" "$IOS_PROJECT"
fi

log "Done"
