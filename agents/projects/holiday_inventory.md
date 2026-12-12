# Project Context: Holiday Village Inventory (`holiday_inventory`)

## Repositories & Architecture
- **Repository (`tgeving/holiday_inventory`):** Full-stack PostgreSQL + Python FastAPI backend + TypeScript/Vite React frontend.
- **Test Suites:** `tests/holiday_inventory/api` (Pytest) and `tests/holiday_inventory/e2e` (Playwright).

## Domain Rules & Data Model
- **Domain:** Catalogs Department 56 holiday village items (buildings, figurines, accessories, trees) across series (`Heritage Village Collection`, `Dickens' Village`, `North Pole Series`, `New England Village Series`, `Christmas In The City Series`, `Seasons Bay`) and numbered physical storage bins.
- **Critical Invariants:**
  - Filtering by series, category/type, or storage bin number must return accurate counts and matching items.
  - Creating, updating, or reassigning an item's storage bin must persist cleanly in PostgreSQL without duplicating records.
  - Required item identifiers (name/title, series, bin location) must enforce validation on API writes (`422` on invalid payloads).

## UI & Test Conventions
- Use semantic Playwright locators (`getByRole`, `getByPlaceholder`, `getByLabel`) and avoid positional `.nth()` indexing.
- Generated API specs target `tests/holiday_inventory/api/test_pr_<N>_api.py` and E2E specs target `tests/holiday_inventory/e2e/pr-<N>-e2e.spec.ts`.