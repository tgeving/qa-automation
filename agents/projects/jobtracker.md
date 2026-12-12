# Project Context: JobFinder Application Tracker (`jobtracker`)

## Repositories & Architecture
- **Backend (`tgeving/jobtracker-backend`):** FastAPI + PostgreSQL (`server.py`, `schema.sql`), running on `http://localhost:8000`.
- **Frontend (`tgeving/jobtracker-frontend`):** React + Vite + TypeScript, running on `http://localhost:5173`.
- **Test Suites:** `tests/jobtracker/api` (Pytest) and `tests/jobtracker/e2e` (Playwright).

## Database & Domain Rules
- **Bucket Tables:** Each pipeline status maps to its own table: `new_jobs_found`, `applied`, `waiting_to_hear_back`, `pending`, `unresponsive`, `declined`, `withdrew`, `disappointed`.
- **Core Columns:** `id`, `company` (required), `position` (required), `date_applied`, `wfh`, `job_link`, `notes`, `interviews`, `created_at`.
- **Critical Invariants:**
  - Moving a job between buckets must insert into the target bucket table and remove from the source bucket table atomically.
  - `All` view aggregates rows across all 8 bucket tables.

## UI Conventions
- Header title: `JobFinder - Application Tracker`.
- Primary controls: `Add New Job`, `Run Scraper`, `Search all buckets` input, `Search` button.
- Modal fields: `Company *`, `Position *`, `Date Applied`, `WFH (Yes/No/Hybrid)`, `Job Link`, `Notes`, `Save Job`, `Cancel`.