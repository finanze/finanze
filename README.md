<div align="center">

**English** · [Deutsch](readme/README.de.md) · [Português](readme/README.pt.md) · [Español](readme/README.es.md) · [Italiano](readme/README.it.md) · [Français](readme/README.fr.md)

</div>

<p align="center">
  <a href="https://github.com/finanze/finanze/releases/latest"><img src="https://img.shields.io/github/v/release/finanze/finanze?style=for-the-badge&color=blue&label=Latest%20Release" alt="Latest release of Finanze"></a>
</p>

<p align="center"><img src="frontend/app/public/finanze-app.png" alt="Finanze logo — self-hosted personal finance and net worth tracker" width="220px"></p>
<h1 align="center">Finanze — Self-hosted Personal Finance & Net Worth Tracker</h1>

<p align="center">
<a href="https://finanze.me">Finanze</a> is an Open Source, private, self-hosted personal finance and portfolio manager that aggregates your assets and investments across banks, brokers, crowdfunding platforms, crypto exchanges & wallets and real estate into a unified application.
It connects to real financial entities via public ways and open banking (PSD2), supports multiple asset types (real estate, crypto, funds, stocks, commodities...) and stores everything in a local encrypted database.
</p>

<h3 align="center">Available On</h3>

<table align="center">
  <tr>
    <td align="center" width="30%"><b>🖥️ Desktop</b></td>
    <td align="center" width="30%"><b>📱 Android</b></td>
    <td align="center" width="40%"><b>🍎 iOS</b></td>
  </tr>
  <tr>
    <td align="center">
      Latest release<br>
      <a href="https://github.com/finanze/finanze/releases/latest">Download here</a>
    </td>
    <td align="center">
      Get it at <br>
      <a href="https://finanze.en.uptodown.com/android" title="Download Finanze"><img src="https://stc.utdstc.com/img/mediakit/isotipo.png" alt="Uptodown" height="14"> Uptodown</a>
      <br>
      <b>or </b><a href="https://github.com/finanze/finanze/releases/latest">Download .apk</a>
    </td>
    <td align="center">
      Install <a href="https://altstore.io/download"><img src="resources/altstore.png" alt="AltStore" height="14"> AltStore</a>, then <a href="https://addaltstore.finanze.me">add the app</a><br>
      <b>or </b>join <a href="https://testflight.finanze.me"><img src="resources/testflight.png" alt="TestFlight" height="14">TestFlight</a><br>
      <b>or </b><a href="https://apps.apple.com/es/app/finanze-portfolio-tracker/id6763042710"><img src="https://developer.apple.com/assets/elements/badges/download-on-the-app-store.svg" alt="Download on the App Store" height="28"></a>*
    </td>
  </tr>
</table>

<h2 align="center"></h2>

<p align="middle">
  <img src="resources/dashboard.png" alt="Finanze net worth dashboard aggregating banks, investments and crypto" width="49%" />
  <img src="resources/m-stocks.png" alt="Finanze mobile stocks and ETFs portfolio view" width="19%" /> 
  <img src="resources/integrations.png" alt="Finanze connected financial entities and open banking accounts" width="49%" /> 
  <img src="resources/budget.png" alt="Finanze earnings and expenses tracking with contribution forecasting" width="49%" /> 
  <img src="resources/realestate.png" alt="Finanze real estate investment tracking with KPIs and metrics" width="49%" />
  <img src="resources/savingscalculator.png" alt="Finanze savings and retirement calculator with multiple scenarios" width="49%" /> 
  <img src="resources/crypto.png" alt="Finanze crypto portfolio tracking across wallets and exchanges" width="49%" /> 
  <img src="resources/activity.png" alt="Finanze crypto portfolio tracking across wallets and exchanges" width="49%" /> 
</p>

## Table of Contents

- [Features](#features)
- [Usage](#usage)
- [Development](#development)
- [Credits](#credits)

## Features

- 🔄 Fetch financial data from multiple entities
- 💼 Support for various financial products:
    - 📈 Stocks, funds, portfolios, accounts, real estate crowdfunding, cryptocurrencies, etc. from real sources or
      imported
    - 🏠 Real estate investments with a variety of metrics and KPIs
    - 🪙 Commodities with market value tracking
- 💵 Earnings and expenses tracking with periodic asset contributions to forecast future positions
- 📊 Cashflow budgets for needs, wants, and investments, with remaining income and per-label spending breakdowns
- 🤖 AI-assisted transaction labeling with custom rules and model suggestions from cloud, self-hosted, or on-device AI providers
- 🧠 AI file import that extracts positions and transactions from statements, PDFs and images
- 💱 Multicurrency support with automatic exchange rate fetching
- 🔐 Local encrypted database for secure data storage
- 🤖 MCP server for AI clients
- 📤 Dynamic and customizable data export to Google Sheets, CSV, TSV and Excel
- 📥 File importing from CSV, TSV, Excel, HTML and PDF with automatic column detection, plus Google Sheets
- ⚙️ Highly configurable with templating for exports and imports
- 📊 Complex savings & retirement calculator with multiple scenarios and variables

### Cashflow Budgeting

Set monthly targets for needs, wants, and investment contributions, then compare them with actual cashflow. See available or exceeded amounts, track the remaining income over time, and drill into spending by label.

### Transaction Labels, Rules, and AI

Create labels and reusable rules to categorize transactions. Rules can match transaction text, type, amount, currency, dates, entities, or IBANs. Preview matches before applying rules, including to existing transactions. AI providers can suggest labels, and decision-capable models can return confidence scores when supported.

### AI Providers

AI powers transaction labeling and file importing. Connect OpenAI (API key), ChatGPT (Plus or Pro plan), OpenRouter, GitHub Copilot, Anthropic Claude through Claude Code, a custom OpenAI-compatible endpoint, or local models under **Entities > Providers > AI providers**. GitHub Copilot and Claude Code are available in desktop and self-hosted distributions.

### Local and Self-Hosted Models

- **Local models:** Run GGUF models with the built-in llama.cpp engine on desktop. Download recommended or Hugging Face models, import a GGUF file, or connect your own llama.cpp server in router mode. Models with a vision projector (`mmproj`) can read images and scanned PDFs.
- **Custom AI:** Connect an OpenAI-compatible API such as Ollama, LM Studio, vLLM, or a single-model llama.cpp server with its base URL and optional API key.

The built-in engine runs models on-device and is desktop-only. External endpoints must be reachable from Finanze.

### MCP Server

Finanze includes a Model Context Protocol (MCP) server that lets compatible AI clients access supported Finanze data and tools. In the app, open **Settings > MCP** to enable it, choose an access mode, and copy a connection snippet for your client. Read-only access is enabled by default. Write access allows supported tools to create, edit, and delete data, connect integrations, and fetch entity data.

### Supported Assets by Financial Entity & Crypto Exchanges

| Financial Entity    | Accounts        | Cards | Funds | Stock/<br>ETFs       | Deposits | Portfolios | Loans/<br>Mortgages | Crypto | Bonds | Specific                  |
| ------------------- | --------------- | ----- | ----- | -------------------- | -------- | ---------- | ------------------- | ------ | ----- | ------------------------- |
| Urbanitae           | ✅              | -     | -     | -                    | -        | -          | -                   | -      | -     | Lending Investments       |
| MyInvestor          | ✅              | ✅    | ✅    | ✅                   | ✅       | ✅         | Credits             | -      | -     |                           |
| SEGO                | ✅              | -     | -     | -                    | -        | -          | -                   | -      | -     | Factoring                 |
| Trade Republic      | ✅              | -     | ✅    | ✅                   | -        | -          | -                   | ✅     | ❌    | Private Markets           |
| Unicaja             | ✅              | ✅    | ❌    | ❌                   | ❌       | -          | ✅                  | -      | -     |                           |
| Wecity              | ✅              | -     | -     | -                    | -        | -          | -                   | -      | -     | Investments               |
| Mintos              | ✅ (Smart Cash) | -     | -     | Single ETFs & Stocks | -        | -          | -                   | ❌     | ❌    | Crowdlending              |
| Freedom24           | ✅              | -     | -     | ✅                   | -        | -          | -                   | ❌     | -     | Old structured placements |
| Indexa Capital      | ✅              | -     | ✅️    | -                    | -        | ✅️         | -                   | -      | -     |                           |
| ING                 | ✅              | ✅    | ✅️    | ✅                   | ❌       | -          | ❌                  | -      | -     |                           |
| Grupo Cajamar       | ✅              | ✅    | ❌️    | ❌                   | ❌       | -          | ✅                  | -      | -     |                           |
| DEGIRO              | ✅              | -     | ✅️    | ✅️                   | -        | -          | -                   | -      | -     |                           |
| Interactive Brokers | ✅              | -     | ❌    | ✅️ Stocks            | -        | -          | -                   | -      | ❌    |                           |
| B100                | ✅              | ✅    | -     | -                    | -        | -          | -                   | -      | -     |                           |
| Crescenta           | -               | -     | ✅    | -                    | -        | -          | -                   | -      | -     |                           |
| Trading 212 (Beta)  | ✅              | -     | -     | ✅                   | -        | -          | -                   | ❌     | -     |                           |

| Crypto Exchange | Crypto            | Specific |
| --------------- | ----------------- | -------- |
| Binance         | ✅ Spot & Futures | Futures  |
| Kraken          | ✅ Spot           |          |

#### Enable Banking Integration

Provides a way to connect to EU banks that are not natively supported by the app, via PSD2 compliant bank account information.
Instructions to set it up can be found in the app Settings/Integrations tab.

#### GoCardless Integration

Only if you already have an account, another option is GoCardless, which also provides PSD2 compliant bank account information for many EU/UK banks.

### Financial Entity & Crypto Exchanges Features

Not all entities support the same features, in general we can group data in the following categories:

- **Global Position**: current financial position including the current state of assets mentioned above, this is
  supported by all entities.
- **Periodic Contributions**: automatic periodic contributions made to investments such as Funds (MyInvestor) or
  Stocks/ETFs (Trade Republic).
- **Transactions**: all the account/investment related transactions, interest payments, stock of fund operations, asset
  maturity, fees...
- **Investment Historic**: aggregates past positions and TXs to create a history of past and current investments (
  deposits are not included here).

| Financial Entity    | Global Position | Periodic<br>Contributions | Transactions<br>(inv. related) | Investment<br>Historic |
| ------------------- | --------------- | ------------------------- | ------------------------------ | ---------------------- |
| Urbanitae           | ✅              | -                         | ✅                             | ✅                     |
| MyInvestor          | ✅              | ✅                        | ✅                             | ❌                     |
| SEGO                | ✅              | -                         | ✅                             | ✅                     |
| Trade Republic      | ✅              | ✅                        | ✅                             | -                      |
| Unicaja             | ✅              | ✅                        | ❌                             | -                      |
| Wecity              | ✅              | -                         | ✅                             | ✅                     |
| Mintos              | ✅              | -                         | Single ETFs & Stocks           | ❌                     |
| Freedom24           | ✅              | -                         | ✅                             | ❌                     |
| Indexa Capital      | ✅              | -                         | ✅                             | -                      |
| ING                 | ✅              | ✅                        | ✅                             | -                      |
| Grupo Cajamar       | ✅              | -                         | ❌                             | -                      |
| DEGIRO              | ✅              | ❌                        | ✅                             | -                      |
| Interactive Brokers | ✅              | ❌                        | ✅⚠️                           | -                      |
| B100                | ✅              | ❌                        | ✅ (interest)                  | -                      |
| Crescenta           | ✅              | -                         | ✅                             | -                      |
| Trading 212 (Beta)  | ✅              | ❌                        | ✅                             | -                      |

| Crypto Exchange | Global Position | Periodic<br>Contributions | Transactions<br>(inv. related) | Investment<br>Historic |
| --------------- | --------------- | ------------------------- | ------------------------------ | ---------------------- |
| Binance         | ✅ Spot         | ❌                        | ✅️                             | -                      |
| Kraken          | ✅ Spot         | ❌                        | ✅ Spot trades and transfers   | -                      |

### Financial Entity notes

Some entities require a 2FA to login or get its data, which doesn't allow to background update, this applies to the
following ones:

- **SEGO** (e-mail)
- **Trade Republic** (mobile app or SMS)
- **Wecity** (SMS)
- Sometimes **MyInvestor** (SMS) and may ask sometimes for captcha
- **DEGIRO** (mobile app confirmation)

Important points to remark:

- **Unicaja**:
    - May fail sometimes in mobile app.
    - If not using the app, it requires setting `UNICAJA_ABCK` environment variable to login, as it uses
      Akamai for antibot protection.
- **Mintos** needs Selenium to resolve reCAPTCHA when not using the app.
- **Trade Republic**, **ING** and **IBKR** only work via app, as require user interaction to log in.
- **Freedom24** D-Account interest (swaps) txs were supported and its related transactions, but not anymore since its
  removal.

### Crypto

Crypto is a bit special, as it is not a financial entity, but a financial product. To add it just set up a wallet,
currently the following are supported:

- **Bitcoin** (xpub supported)
- **Ethereum**: ERC20 tokens are supported too.
- **Litecoin** (xpub supported)
- **Tron**: TRC20 tokens are supported too.
- **Binance Smart Chain**: BSC tokens are supported too (requires Etherscan integration setup with an API Key).

For on-chain wallets, **Global Position** is available and transaction support is a work in progress.

Some financial entities such as Trade Republic support crypto too.

#### Kraken

The Kraken Spot integration syncs fiat and crypto balances, spot trade fills, purchases, sales and conversions made in the
Kraken app, deposits, withdrawals, and their fees. Crypto deposits and withdrawals are recorded with their value in euros
at the time they were made.
The first sync imports the available history; subsequent syncs fetch recent activity and skip transactions already imported.
Margin trades, futures, and staking reward history are not included.

1. In [Kraken Pro](https://pro.kraken.com/), go to **Settings → API → Create API key**.
2. Enable only **Query Funds**, **Query Closed Orders & Trades**, and **Query Ledger Entries**, then generate the key.
3. In Finanze, go to **Integrations → Entities → Crypto Exchanges → Kraken**, select **Connect**, and enter the API key
   and private key (the API secret).

See [Kraken’s API key guide](https://support.kraken.com/articles/360000919966-how-to-create-an-api-key) for details.

#### Zerion

Zerion is also supported (by providing your free API key), which allows to multiple crypto asset tracking and DeFi.

#### BTB Finance

BTB Finance is an optional, read-only alternative that needs no API key. It is off by default.

- **Covers**: lending on Aave V3, SparkLend, HyperLend and Venus (deposits and debt), vaults, staking, Uniswap-style liquidity pools and, optionally, wallet tokens, on the main EVM networks.
- **Not covered**: Curve and other lending markets.
- **Privacy**: your public wallet addresses are sent to BTB Finance ([policy](https://mcp.btb.finance/privacy)).

#### Other entity types

This app also is capable of tracking market forecast platforms such as Polymarket, tracking transactions, PnL and current & historic positions (not manual data).

### Commodities

Manual commodity input is feature that allows to track market value for them. Currently, the following are supported:

- **Gold**
- **Silver**
- **Platinum**
- **Palladium**

<a id="export-import"></a>
### Export and Importing

Positions and transactions can be imported and exported in several ways:

- **Files**: export to CSV, TSV and Excel. Import from CSV, TSV, Excel (XLS/XLSX), HTML tables and text-based PDFs.
  Columns are detected automatically, or mapped manually or with a saved template, with a preview before saving.
- **AI import**: extracts data without templates from the file formats above, plain text and images (PNG, JPEG, WebP,
  GIF, plus HEIC on mobile), including scanned PDFs. Supports extra instructions and fallback providers. Images and
  scanned PDFs require a vision-capable model. Results are previewed before saving.
- **Google Sheets**: export and import by connecting a Google account under **Entities > Providers**. Imported
  spreadsheet data is its own source, so each import replaces previous Google Sheets data without affecting real or
  manual data.

#### Templating

Exporting and importing is highly customizable using templates, which allows to define the structure of the tables,
data formatting, filters and other features. Templates are optional for file imports and define Google Sheets imports.

Check [Export and Importing](#export-import) for more technical info.

## Usage

### Download

Download the latest version of the app from the [Releases](https://github.com/finanze/finanze/releases) for your OS.

Want to try the latest in-development features? Grab a build from the rolling
[`next` pre-release](https://github.com/finanze/finanze/releases/tag/next), which is automatically updated on every push
to `develop`. These builds may be unstable and not intended for production use.

### Docker

Two Docker images are available, a Selenium one (`latest-selenium`) and a lighter default one (`latest`).

In case you don't use Mintos, `latest` is highly recommended.
The first one is required for Mintos, as it contains Selenium and reCAPTCHA resolution related Python and SO
dependencies (like ffmpeg).

Both are available at Docker Hub [finanze/finanze](https://hub.docker.com/r/finanze/finanze).

Frontend is available at [finanze/finanze-frontend](https://hub.docker.com/r/finanze/finanze-frontend).

Checkout example [docker-compose.yml](docker-compose.yml) for a complete setup.

## Development

This project requires `Python 3.14`.
For the frontend use `pnpm`, and `node 24`.

### Setup

1. Clone the repository:

    ```sh
    git clone https://github.com/finanze/finanze.git
    cd finanze
    ```

2. Create a virtual environment and activate it (recommended Pyenv for version management):

    ```sh
    python3 -m venv venv
    source venv/bin/activate
    ```

3. Install the required dependencies:

    ```sh
    pip install -r requirements.txt -r requirements-dev.txt -r requirements-lint.txt -r requirements-packaging.txt
    pip install -r requirements-selenium.txt  # If you want to use Selenium for reCAPTCHA, only for Mintos
    pre-commit install
    ```

4. Setup frontend:

    ```sh
    cd frontend/app
    pnpm install
                         # ---- Mobile SPECIFIC ----
    pnpm install:pyodide # For mobile app initial setup, it will download Pyodide and all required Python dependencies for mobile backend
    ```

5. Run it

    ```sh
    python ./finanze/finanze --port 7592 --data-dir .storage --log-dir .storage/logs --log-level DEBUG --third-party-log-level DEBUG

    cd frontend/app
    pnpm dev            # For electron desktop app

                        # ---- Mobile SPECIFIC ----
    pnpm dev:mobile     # For mobile app (web feature limited, but useful for basic development and testing)
    pnpm cap:ios        # For iOS development (requires Xcode and Mac)
    pnpm cap:android    # For Android development (requires Android Studio and related SDKs
    pnpm cap:sync       # To sync changes to native projects after frontend development

                        # ---- App Store SPECIFIC ----
    pnpm cap:sync:store # Same as above but this excludes all non App/Play Store compliant stuff (entity connections)
    ```

#### Mobile specific step

6. TLS client for mobile (required for some entities needing TLS fingerprint impersonation):

    Requires: Go, full Xcode with iOS and simulator SDKs (iOS), JDK 21+ and Android NDK r28+ (Android), gomobile (
    `go install golang.org/x/mobile/cmd/gomobile@latest && go install golang.org/x/mobile/cmd/gobind@latest`).

    ```sh
    cd frontend/app           # If not already
    go mod tidy -C native/tlsclient
    pnpm native:setup         # Builds iOS xcframework + Android AAR and copies to native projects
    # Or build only the platform you need:
    pnpm native:setup:ios
    pnpm native:setup:android
    ```

    <details>
    <summary>Android and iOS toolchain setup</summary>

    **Android setup:** Install **NDK (Side by side)** in Android Studio > SDK Manager > SDK Tools.
    The native build automatically selects the newest complete NDK installation under the SDK's `ndk/` directory,
    using `ANDROID_HOME`, then `ANDROID_SDK_ROOT`, or the default SDK location
    (`~/Library/Android/sdk` on macOS, `~/Android/Sdk` on Linux).
    Set `ANDROID_NDK_HOME` (or `ANDROID_NDK_ROOT`) to override detection; an invalid override fails instead of falling back.
    Set `JAVA_HOME` to a JDK, not a JRE; if unset, the native build warns and checks the Java tools on `PATH`.

    ```sh
    # macOS: select an installed JDK 21
    export JAVA_HOME="$(/usr/libexec/java_home -v 21)"
    # Only needed for custom SDK/NDK locations or to pin an NDK version:
    export ANDROID_HOME="$HOME/Library/Android/sdk"
    export ANDROID_NDK_HOME="$ANDROID_HOME/ndk/<installed-version>"
    ```

    Replace `<installed-version>` with the installed NDK folder name. Add exports you need to your shell profile
    (for example, `~/.zshrc`) to keep them across terminals.

    **iOS setup (macOS):** Command Line Tools alone are not enough. Install and open Xcode to finish its initial setup
    and install the iOS platform components. If `xcode-select -p` points to `/Library/Developer/CommandLineTools`
    or another Xcode installation, override the developer directory for the setup command:

    ```sh
    DEVELOPER_DIR="/Applications/Xcode.app/Contents/Developer" pnpm native:setup:ios
    ```

    Adjust the path if Xcode is installed elsewhere. To select it for all future commands instead:
    `sudo xcode-select --switch /Applications/Xcode.app/Contents/Developer`.
    The native build checks both iOS SDKs before building and reports how to set `DEVELOPER_DIR` if unavailable.

    </details>

#### Other

##### Formatting

    ```sh
    ruff format

    cd frontend/app
    pnpm format
    ```

##### Executing tests

    ```sh
    pytest              # Backend

    cd frontend/app
    pnpm test           # Frontend

    cd e2e/standard
    pnpm test           # Web based E2E

    cd e2e/mobile
    pnpm local:both     # Mobile based basic E2E
    ```

### Environment Variables

Checkout example docker-compose.yml for the environment variables that can be used to override the default config, most
important ones are::

- `USERNAME` and `PASSWORD` optional, to auto start session on load.
- `MULTI_USER` optional, to allow multiple user sign up (only recommended for local development).
- Other Selenium related ones.

## License

Finanze is open-source software licensed under the [AGPLv3](./LICENSE).

If you are interested in using Finanze in a proprietary environment or need a commercial license that bypasses AGPLv3 obligations, please contact us at `contact@finanze.me`.

## Attributions & Credits

- Powered by [CoinGecko](https://www.coingecko.com/).
- Powered by [CoinMarketCap](https://coinmarketcap.com/).
- Powered by [CryptoCompare](https://www.cryptocompare.com/).
- [Pyodide](https://github.com/pyodide/pyodide) is used for mobile backend compatibility.
- Llama.cpp icon from [ggml-org/llama.brand](https://github.com/ggml-org/llama.brand), used under
  its [brand usage policy](https://github.com/ggml-org/llama.brand/blob/master/BRAND-USAGE.md) (CC BY-NC 4.0).
- Trade Republic client is based on project [pytr-org/pytr](https://github.com/pytr-org/pytr), although it has been
  heavily modified, this library has been vital for the entity integration.
- Selenium reCAPTCHA resolution is based
  on [sarperavci/GoogleRecaptchaBypass](https://github.com/sarperavci/GoogleRecaptchaBypass/tree/selenium)
  project, using a slightly modified version of Selenium version. In an attempt of using Playwright I made an adaptation
  for it [here](finanze/infrastructure/client/entity/financial/mintos/recaptcha_solver_playwright.py), it works, but has some troubles
  with headless mode.

---

<small>\* App Store version has limited features and does not support bank connections. Use AltStore or TestFlight for
the full experience.</small>
