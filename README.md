# VAHAN Vehicle Scraper

Production-quality Python application for **bulk vehicle verification** through browser automation on the official [VAHAN NRS Citizen Vehicle Search](https://vahan.parivahan.gov.in/nrservices/faces/user/citizen/searchstatus.xhtml) portal.

Reads vehicle registration numbers from Excel, opens the VAHAN website in a visible Chromium browser, pauses for manual CAPTCHA solving, extracts all available vehicle details, and writes structured results to Excel — with checkpoint-based resume support.

> **Important:** The VAHAN NRS citizen portal allows only **3 vehicle searches per day per registered mobile number**. The scraper works correctly within that limit. For larger lists, run once per day and use checkpoint resume until all vehicles are processed.

---

## Features

- Excel input/output (`vehicle_no` → structured vehicle fields + `raw_data` JSON)
- Playwright Chromium in **visible mode** with **persistent browser profile**
- Manual CAPTCHA workflow (`input()` pause — no CAPTCHA bypass)
- Generic page parser — extracts **all** visible key-value pairs, not just hardcoded fields
- Centralised selector configuration in `config.py` for easy maintenance
- Checkpoint resume via `checkpoint.json` (designed for the **3 vehicles/day** portal limit)
- Per-vehicle screenshots (`screenshots/`)
- Structured logging with Loguru (`logs/scraper.log`)
- Typer CLI: `run`, `validate`, `stats`
- Random 2–5 s delays between vehicles
- Graceful error handling — failed rows get `status=FAILED` and processing continues

---

## Project Architecture

```
vehicle_scraper/
├── app.py                  # Typer CLI entry point
├── config.py               # Settings, selectors, field mappings (single source of truth)
├── requirements.txt
├── .env                    # Environment overrides
├── data/
│   ├── input.xlsx          # Input vehicle numbers
│   └── output.xlsx         # Scraped results (created at runtime)
├── logs/scraper.log
├── screenshots/
├── browser_profile/        # Persistent Chromium profile (cookies/session)
├── checkpoint.json         # Resume state (created at runtime)
└── src/
    ├── excel_handler.py    # Pandas/OpenPyXL read & write
    ├── scraper.py          # Playwright browser automation + orchestrator
    ├── parser.py           # Generic DOM key-value extraction
    ├── models.py           # Pydantic data models
    ├── checkpoint.py       # Resume checkpoint management
    ├── logger.py           # Loguru configuration
    └── utils.py            # Selectors helpers, delays, vehicle number split
```

### Data flow

```
input.xlsx
    │
    ▼
ExcelHandler.read_vehicles()
    │
    ▼
ScrapeOrchestrator (sequential loop)
    │
    ├──► VahanScraper.scrape_vehicle()
    │         ├── Fill vehicle number
    │         ├── Detect CAPTCHA → pause for user
    │         ├── Submit & wait for results
    │         └── VahanResultParser.extract_raw_data()
    │
    ├──► ExcelHandler.append_result()
    ├──► CheckpointManager.update_after_vehicle()
    └──► random_delay(2–5 s)
    │
    ▼
output.xlsx + screenshots/ + checkpoint.json
```

### Selector maintenance

All CSS/text selectors live in `config.py` → `VahanSelectors`. Each target has a **list of fallback selectors** tried in order. When VAHAN changes its layout:

1. Open the portal in a browser and inspect the new elements.
2. Update the relevant list in `VahanSelectors` in `config.py`.
3. Re-run `python app.py run`.

No selector strings are scattered elsewhere in the codebase.

---

## Requirements

- Python **3.12+**
- macOS / Linux / Windows
- Internet connection

---

## Installation

### 1. Clone / enter the project

```bash
cd vehicle_scraper
```

### 2. Create a virtual environment

```bash
python3.12 -m venv .venv
source .venv/bin/activate        # macOS / Linux
# .venv\Scripts\activate           # Windows
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Install Playwright browsers

```bash
playwright install chromium
```

---

## Excel Input Format

Place your file at `data/input.xlsx` with a single required column:

| vehicle_no   |
|--------------|
| DL1AB1234    |
| HR55AB1234   |
| UP14CD1234   |

- Column name must be exactly `vehicle_no`
- Registration numbers are normalised (uppercase, spaces/dashes removed)
- A sample file is included for reference

---

## Output Format

Results are written to `data/output.xlsx` with **47 columns** — every field the NRS portal displays, plus a full JSON backup.

**Structured columns** (mapped automatically from portal labels):

| Group | Columns |
|-------|---------|
| Registration | `vehicle_no`, `registration_date`, `registration_valid_upto`, `registering_authority`, `rto_name`, `state` |
| Owner | `owner_name`, `owner_father_name`, `present_address`, `permanent_address` |
| Vehicle | `vehicle_class`, `vehicle_category`, `vehicle_type`, `chassis_no`, `engine_no`, `maker_model`, `manufacturer`, `model`, `body_type`, `fuel_type`, `color` |
| Capacity / weight | `seating_capacity`, `standing_capacity`, `sleeper_capacity`, `unladen_weight`, `gross_vehicle_weight` |
| Compliance | `norms_type`, `emission_norms`, `financier`, `insurance_company`, `insurance_policy_no`, `insurance_valid_upto`, `fitness_valid_upto`, `tax_valid_upto`, `pollution_valid_upto`, `pucc_no` |
| Permit | `permit_no`, `permit_type`, `permit_valid_upto`, `national_permit_no`, `national_permit_valid_upto` |
| Status | `rc_status`, `vehicle_status`, `status` (scrape outcome: `SUCCESS`/`FAILED`) |
| Meta | `error_message`, `scraped_at`, `raw_data` |

**`raw_data`** — JSON containing **every** label-value pair extracted from the page, including fields not in the table above. Nothing is discarded.

Unavailable fields are set to `N/A`. Add new portal label mappings in `config.py` → `FIELD_MAPPING`.

---

## Daily search limit (3 per phone number)

The official [VAHAN NRS citizen portal](https://vahan.parivahan.gov.in/nrservices/faces/user/citizen/searchstatus.xhtml) enforces a **maximum of 3 vehicle lookups per day** for each registered mobile number. This is a portal-side restriction — not a limitation of this scraper.

| Topic | Detail |
|-------|--------|
| Limit | **3 searches / day / mobile number** |
| Scraper behaviour | Works normally for each allowed search (login, CAPTCHA, extraction, Excel output) |
| After 3 searches | The portal blocks further lookups until the next day (same phone number) |
| Large input files | Use **checkpoint resume** — process up to 3 vehicles per day, then continue the next day |

### Recommended daily workflow

```bash
python app.py validate    # optional — check input before using search quota
python app.py run         # process today's vehicles (stop after 3 if limit reached)
python app.py stats       # check progress
```

When prompted `Resume from last checkpoint? (y/n):`, choose **y** on subsequent days to continue where you left off.

**Example:** 39 vehicles in `input.xlsx` at 3 per day ≈ **13 days** with one mobile number.

### Tips so you don't waste daily searches

- Validate registration numbers before running (`python app.py validate`)
- Solve CAPTCHA and click **Vahan Search** before pressing ENTER in the terminal
- Always **resume** from checkpoint — do not restart from row 0 unless intentional
- One failed search still counts toward your daily quota on the portal

This tool does **not** bypass or increase the portal's daily limit. Use only registered accounts and comply with the portal's terms of use.

---

## Running the Application

### Validate input file

```bash
python app.py validate
```

### Start scraping

```bash
python app.py run
```

On first run:

1. A Chromium window opens using the persistent profile in `browser_profile/`
2. **Citizen login** (one-time per browser profile):
   - Enter your registered mobile number
   - Enter the verification code (CAPTCHA) and click **Next**
   - Complete OTP if prompted
   - Press **ENTER** in the terminal when the vehicle search form appears
3. For each vehicle, the scraper fills the registration number
4. When a search CAPTCHA appears, solve it in the browser, click **Vahan Search**, then press **ENTER** in the terminal
5. Data is extracted and saved; the next vehicle is processed after a 2–5 s delay

The persistent profile in `browser_profile/` keeps your login session — you typically only log in once.

**Daily limit:** Plan for **at most 3 vehicles per run per day** per phone number. If you have more rows in Excel, stop after 3 successful searches and run again the next day with resume enabled.

### Resume from checkpoint

If `checkpoint.json` exists, you are prompted:

```
Resume from last checkpoint? (y/n):
```

- **y** — continues from the row after the last processed vehicle
- **n** — starts from the beginning (existing output rows are appended, not overwritten)

Force a fresh start:

```bash
python app.py run --no-resume
python app.py run --reset-checkpoint   # deletes checkpoint first
```

### View statistics

```bash
python app.py stats
```

---

## CAPTCHA & Login Workflow

This tool **does not** attempt to bypass CAPTCHA or automate login.

### Citizen login (first visit)

The NRS citizen portal shows a login gate before vehicle search:

1. Mobile number + verification code + **Next**
2. OTP if required for your account
3. Terminal pauses: `Complete login in browser, then press ENTER...`

### Per-vehicle search CAPTCHA

For each vehicle after login:

1. Vehicle number is filled automatically (`regn_no1_exact`)
2. Search CAPTCHA is detected (`txt_ALPHA_NUMERIC`)
3. Execution pauses: `Solve CAPTCHA and press ENTER...`
4. Solve CAPTCHA in the browser and click **Vahan Search**
5. Press ENTER in the terminal to continue extraction

---

## Screenshots

| Event   | Path                              |
|---------|-----------------------------------|
| Success | `screenshots/DL1AB1234.png`       |
| Failure | `screenshots/error_DL1AB1234.png` |

Disable via `.env`:

```
SCREENSHOT_ON_SUCCESS=false
SCREENSHOT_ON_ERROR=false
```

---

## Configuration (`.env`)

| Variable               | Default                                              | Description                    |
|------------------------|------------------------------------------------------|--------------------------------|
| `VAHAN_URL`            | `https://vahan.parivahan.gov.in/nrservices/faces/user/citizen/searchstatus.xhtml` | Primary portal URL |
| `VAHAN_FALLBACK_URL`   | `https://vahan.parivahan.gov.in/nrservices/faces/user/searchstatus.xhtml`       | Fallback URL       |
| `HEADLESS`             | `false`                                              | Must stay `false` for CAPTCHA  |
| `MIN_DELAY_SECONDS`    | `2.0`                                                | Min delay between vehicles     |
| `MAX_DELAY_SECONDS`    | `5.0`                                                | Max delay between vehicles     |
| `PAGE_TIMEOUT_MS`      | `60000`                                              | Element timeout                |

---

## Troubleshooting

### Browser does not open

```bash
playwright install chromium
```

Ensure `HEADLESS=false` in `.env`.

### "Vehicle search form not found" / citizen login

The NRS portal requires citizen login before search. In the browser:

1. Register at **Create account** if you don't have one
2. Log in with mobile + verification code
3. Complete OTP when prompted

Session is saved in `browser_profile/`. Delete that folder to force a fresh login.

### "Could not locate vehicle number input field(s)"

VAHAN changed the form layout. Inspect the page and update `VahanSelectors` in `config.py`:

- `vehicle_number_single` (NRS field: `regn_no1_exact`)
- `citizen_login_mobile` / `citizen_login_submit` (login gate)

### "No vehicle data could be extracted"

The results panel selectors may have changed. Update `result_container` in `config.py`.

### "Page timeout"

- Increase `PAGE_TIMEOUT_MS` and `NAVIGATION_TIMEOUT_MS` in `.env`
- Check your internet connection
- The portal may be temporarily down — try again later

### "Vehicle record not found"

The registration number may be invalid, not digitised, or entered in the wrong format. Verify manually on the VAHAN portal.

### CAPTCHA keeps appearing

Normal behaviour — solve manually each time. Do not automate CAPTCHA.

### "Daily limit reached" / searches blocked after 3 vehicles

The VAHAN portal allows only **3 vehicle searches per day per mobile number**. This is expected portal behaviour, not a scraper bug.

- Wait until the next calendar day (same registered number)
- Run `python app.py run` and resume from checkpoint
- Do not attempt to bypass the limit — it violates portal terms of use

### Resume processes duplicate rows

Output is **appended** on resume. If you restart from row 0 without `--reset-checkpoint`, duplicates may appear in `output.xlsx`. Use `--no-resume` with a clean output file, or delete `checkpoint.json`.

### Permission errors on `browser_profile/`

```bash
rm -rf browser_profile/
```

A fresh profile will be created on the next run.

---

## Common Errors

| Error | Cause | Fix |
|-------|-------|-----|
| `Input file not found` | Missing `data/input.xlsx` | Add input file |
| `Missing required column 'vehicle_no'` | Wrong column name | Rename column to `vehicle_no` |
| `SiteUnavailableError` | Portal unreachable | Check URL / network |
| `PageTimeoutError` | Slow portal or layout change | Increase timeouts; update selectors |
| `VehicleNotFoundError` | Invalid / unregistered number | Verify number manually |
| Portal blocks search after 3 tries | Daily quota exhausted for that phone number | Resume next day; 3 searches/day/mobile |

---

## Logging

Logs are written to `logs/scraper.log` and echoed to the console.

Logged events:

- Browser start / stop
- Vehicle processing start / success / failure
- Checkpoint updates
- Output file saves
- Screenshot paths

---

## Development Notes

- **Sequential processing only** — no parallelism (reduces anti-bot risk)
- **Type hints** throughout; Pydantic models for data validation
- **Dependency injection** in `app.py` → `_build_components()`
- **SOLID**: scraper (browser), parser (extraction), excel_handler (I/O), orchestrator (batch logic) are separate
- Unknown portal fields are preserved in `raw_data` JSON for future mapping

---

## Legal & Ethical Notice

This tool automates interaction with a government portal for legitimate bulk verification workflows. Users are responsible for:

- Complying with the portal's terms of service (including the **3 searches/day/mobile** limit)
- Solving CAPTCHAs manually
- Not overloading the server or circumventing daily search quotas (built-in delays help)
- Handling personal data (owner names, etc.) in accordance with applicable privacy laws

---

## License

Provided as-is for authorised vehicle verification use cases.
