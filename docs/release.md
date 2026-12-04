# Public GitHub and Streamlit release

## Repository metadata

**Repository name** `atlas-quantitative-risk-engine`

**Description** Python portfolio optimisation and quantitative risk research with market stress testing, walk-forward backtests, Monte Carlo simulation and a credential-free Streamlit demo.

**Topics** `quantitative-finance`, `portfolio-optimization`, `risk-management`, `monte-carlo`, `backtesting`, `value-at-risk`, `stress-testing`, `streamlit`, `python`, `financial-modeling`

## Publication

1. In GitHub, create an empty **public** repository named `atlas-quantitative-risk-engine`. Leave the README, license and .gitignore initialization options unchecked.
2. From the local project's terminal, review the release commit. Set the repository-specific author email to the GitHub-provided noreply address in **Settings → Emails**. Amend the local release commit to associate it with your GitHub account before the first push.
3. Copy the repository HTTPS URL from GitHub Quick Setup, authenticate through Git Credential Manager or GitHub CLI, and push `main`.

```powershell
git status --short --branch
git show --stat --oneline HEAD
git config --local user.email 'YOUR_GITHUB_NOREPLY_ADDRESS'
git commit --amend --reset-author --no-edit
git remote add origin https://github.com/YOUR-OWNER/atlas-quantitative-risk-engine.git
git push -u origin main
```

Add the description and topics to the repository's **About** section. Repository files include code, synthetic screenshots, the symbol universe and aggregate audit results. Databases, detailed provider metadata, factor data and generated workbooks are local artifacts. [GitHub publication guide](https://docs.github.com/en/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github) · [Commit email settings](https://docs.github.com/en/account-and-profile/how-tos/email-preferences/setting-your-commit-email-address)

If Windows Git reports ownership differences for this workspace, use `git -c "safe.directory=$($PWD.Path.Replace('\','/'))"` in place of `git` for the commands above from the project directory. This scopes trust to the command and the checked workspace.

## Community Cloud

1. Sign in to [Streamlit Community Cloud](https://share.streamlit.io/) with access to the GitHub repository. Choose **Create app** and deploy from GitHub.
2. Select `YOUR-OWNER/atlas-quantitative-risk-engine`, branch `main`, and main file path `streamlit_app.py`.
3. Open **Advanced settings**, select **Python 3.12**, and leave **Secrets** empty. Community Cloud reads the root `requirements.txt` and `.streamlit/config.toml`.
4. Deploy. Once the app starts, confirm the **SYNTHETIC DEMO** banner, open Risk Analytics and use **Prepare Excel report → Download prepared workbook** on Executive Overview.

The hosted entry point generates synthetic prices in an in-memory SQLite database. It requires network access for the platform to install dependencies on deployment. The running demo requires no outbound data connection, provider credentials or persistent storage. The separate `dashboard/app.py` entry point is for local market research. [Streamlit deployment guide](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy) · [File organization](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/file-organization)

## Calendar and market-data verification

The 4 December 2026 release audit rechecked the local Yahoo snapshot. It found no duplicate symbol/date keys, invalid dates, nonpositive valid instrument prices, or mismatches with the stored instrument currencies. The 50 US-listed series matched all 234,845 expected NYSE sessions within each observed span.

Yahoo chart metadata supplied a first-trade timestamp, exchange time zone and quote currency for all 58 instruments and both FX pairs. The earliest cached mark follows the reported first-trade date for 50 instruments and matches it for eight. No cached mark predates that metadata, and all 60 quote currencies match configuration. A snapshot start is bounded by the query and provider coverage. Yahoo first-trade metadata is not an independent certification of the legal listing date. [Yahoo metadata interface](https://ranaroussi.github.io/yfinance/reference/api/yfinance.Ticker.get_history_metadata.html)

- **Tokyo cash equities.** All 23 out-of-calendar Toyota rows repeated the prior close with zero volume. They are reported as closed-session placeholders. Exact stress endpoints exclude closed Tokyo sessions, which reduces 2018 correction coverage from 57/58 to **56/58**. The open-session Toyota gaps on 2009-09-01, 2010-07-20 and 2010-09-15 remain unresolved. [JPX holiday rules](https://www.jpx.co.jp/english/faq/others_general.html) · [Japanese Cabinet Office national holiday series](https://data.e-gov.go.jp/data/ja/dataset/cao_20190522_0002)
- **NSE cash equities.** The audit uses the 2026 NSE holiday circular and includes the Union Budget and Muhurat Sunday sessions. Both `RELIANCE.NS` and `INFY.NS` contain 227 of the 229 expected sessions through 2026-12-03. Both provider series omit 2026-02-01 and 2026-11-08. Other years remain outside the documented NSE calendar coverage. [NSE holiday circular](https://nsearchives.nseindia.com/content/circulars/CMTR71775.pdf) · [Union Budget session](https://nsearchives.nseindia.com/content/circulars/CMTR72349.pdf) · [Muhurat session activity](https://nsearchives.nseindia.com/web/mediaattachment/2026-11/Market_Pulse_November_2026.pdf#page=130)
- **USD conversion.** `USDINR=X` and `USDJPY=X` quote local units per USD. Local marks are divided by these rates. `EURUSD=X` and `GBPUSD=X` are USD-per-unit exposures, so their own returns require no additional conversion. The FRED INR and JPY series may substitute only as full-series fallbacks. Exact historical USD endpoints require same-date observations. [FRED INR conventions](https://fred.stlouisfed.org/series/DEXINUS) · [FRED JPY conventions](https://fred.stlouisfed.org/series/DEXJPUS)
- **Stooq and historical limits.** The four Stooq pilot responses did not conform to the required CSV schema, so no Stooq values entered the audit. The universe uses today’s instruments, and the local data snapshot cannot reproduce point-in-time vendor revisions, index membership or factor releases. Survivorship, selection and historical vintage bias remain. [Full methodology and limitations](limitations.md)

## Validation

A fresh Windows Python 3.12.10 environment installed the pinned dependencies, and `pip check` reported no broken requirements. All **51 tests passed** in a fresh export of the Git index. The public dashboard tests exercise all 11 pages, the Monte Carlo and walk-forward controls, and the bytes of the public Excel download. During these tests outbound Python socket connections are prohibited. The release checkout contained only `universe.csv` in its data directory both before and after testing. The local public server health endpoint returned `ok`.

Separate smoke tests used the retained private snapshot for Executive Overview, Data Quality and the 2018 market correction scenario. GitHub Actions is configured for Ubuntu and Windows with Python 3.12. Remote CI and Community Cloud execution are pending publication.
