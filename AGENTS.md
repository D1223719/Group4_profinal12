# Project contribution rules

## Scope and structure

- Implement application code under `app/`, tests under `tests/`, Gherkin acceptance specifications under `features/`, and research decisions and proposal material under `docs/`.
- Implement only behavior supported by a User Story and acceptance criteria. Preserve existing group work and the fixed V1 baseline; do not broaden or redesign the strategy without group agreement.
- Do not add machine learning or smart-weight optimization to the week-three MVP.
- Keep data paths relative to the project root. Do not commit machine-specific paths, user names, credentials, or environment folders.

## Research and backtest integrity

- Use only information available at or before each signal timestamp. Keep signal and execution dates separate; do not use future constituents or survivor-only lists.
- Do not random-split time-series data. If a later course task uses model fitting, use chronological validation and keep out-of-sample observations out of tuning.
- Charge configured transaction costs and do not assume fills for suspended, missing-price, or zero-volume observations.
- Never replace unknown dividends or returns with zero without a documented, justified rule.
- Label unverified return, PIT, execution, and delisting assumptions as exploratory. Do not enable formal benchmark comparisons until source definitions are verified.

## Data safety and validation

- Treat TEJ exports, processed row-level data, portfolio holdings, trade records, and data-derived reports as licensed unless a sharing right is confirmed. Keep them out of source control using `.gitignore`.
- Do not rewrite or delete source data as part of code changes.
- Add focused tests for changed behavior; run the documented test suite and compile check before reporting completion.
- Update relevant documentation and acceptance scenarios when behavior changes.
- Do not commit, push, create a PR, or merge without explicit group/user approval.
