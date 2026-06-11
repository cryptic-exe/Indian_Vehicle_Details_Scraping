"""
Playwright-based VAHAN vehicle information scraper.

Uses a persistent browser profile so cookies and sessions survive restarts.
CAPTCHA solving is always manual — the scraper pauses and waits for ENTER.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from loguru import logger
from playwright.sync_api import BrowserContext, Page, Playwright, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from config import Settings, VahanSelectors
from src.models import ScrapeStatus, VehicleOutput
from src.parser import VahanResultParser
from src.utils import (
    click_first_visible,
    extract_visible_error,
    fill_first_visible,
    find_first_visible,
    is_captcha_present,
    page_contains_not_found,
    random_delay,
    sanitize_filename,
    split_vehicle_number,
)

if TYPE_CHECKING:
    from src.excel_handler import ExcelHandler


class ScraperError(Exception):
    """Base exception for scraper failures."""


class PageTimeoutError(ScraperError):
    """Page or navigation timed out."""


class VehicleNotFoundError(ScraperError):
    """Vehicle record was not found on the portal."""


class CaptchaRequiredError(ScraperError):
    """CAPTCHA must be solved before continuing."""


class SiteUnavailableError(ScraperError):
    """VAHAN portal is unreachable or returned an unexpected response."""


class VahanScraper:
    """
    Browser automation scraper for the VAHAN vehicle details portal.

    Dependencies (settings, parser, excel handler) are injected via the
    constructor to keep the class testable and aligned with SOLID principles.
    """

    def __init__(
        self,
        settings: Settings,
        parser: VahanResultParser | None = None,
        excel_handler: ExcelHandler | None = None,
    ) -> None:
        self._settings = settings
        self._selectors: VahanSelectors = settings.selectors
        self._parser = parser or VahanResultParser(self._selectors)
        self._excel_handler = excel_handler

        self._playwright: Playwright | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Launch Chromium with a persistent profile in visible mode."""
        profile_dir = self._settings.browser_profile_dir
        profile_dir.mkdir(parents=True, exist_ok=True)
        self._settings.screenshots_dir.mkdir(parents=True, exist_ok=True)

        logger.info("Starting Chromium (persistent profile: {})", profile_dir)

        self._playwright = sync_playwright().start()
        self._context = self._playwright.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            headless=self._settings.headless,
            slow_mo=self._settings.browser_slow_mo,
            viewport={
                "width": self._settings.viewport_width,
                "height": self._settings.viewport_height,
            },
            args=["--disable-blink-features=AutomationControlled"],
        )
        self._context.set_default_timeout(self._settings.page_timeout_ms)
        self._context.set_default_navigation_timeout(self._settings.navigation_timeout_ms)

        if self._context.pages:
            self._page = self._context.pages[0]
        else:
            self._page = self._context.new_page()

        logger.info("Browser started successfully.")
        self._navigate_to_portal()

    def stop(self) -> None:
        """Close browser and release Playwright resources."""
        try:
            if self._context:
                self._context.close()
            if self._playwright:
                self._playwright.stop()
        except Exception as exc:
            logger.warning("Error during browser shutdown: {}", exc)
        finally:
            self._context = None
            self._playwright = None
            self._page = None
            logger.info("Browser stopped.")

    @property
    def page(self) -> Page:
        if self._page is None:
            raise ScraperError("Browser not started. Call start() first.")
        return self._page

    # ------------------------------------------------------------------
    # Navigation
    # ------------------------------------------------------------------

    def _navigate_to_portal(self) -> None:
        """Open the VAHAN NRS portal, trying fallback URL on failure."""
        urls = [self._settings.vahan_url, self._settings.vahan_fallback_url]
        last_error: Exception | None = None

        for url in urls:
            try:
                logger.info("Navigating to {}", url)
                self.page.goto(url, wait_until="domcontentloaded")
                self._dismiss_overlays()
                self._ensure_vehicle_search_ready()
                logger.info("Portal ready for vehicle searches.")
                return
            except Exception as exc:
                last_error = exc
                logger.warning("Failed to load {}: {}", url, exc)

        raise SiteUnavailableError(
            f"Could not reach VAHAN portal. Last error: {last_error}"
        )

    def _dismiss_overlays(self) -> None:
        """Close common modal dialogs / cookie banners if present."""
        dismiss_selectors = [
            'button:has-text("Close")',
            'button:has-text("OK")',
            'button:has-text("Accept")',
            ".ui-dialog-titlebar-close",
        ]
        for selector in dismiss_selectors:
            try:
                btn = self.page.locator(selector).first
                if btn.is_visible(timeout=1_000):
                    btn.click()
            except Exception:
                continue

    def _is_vehicle_search_ready(self) -> bool:
        """True when the vehicle registration search form is visible."""
        return self._vehicle_input_visible()

    def _is_citizen_login_page(self) -> bool:
        """True when the NRS citizen login gate is shown (mobile + verification code)."""
        mobile = find_first_visible(
            self.page,
            self._selectors.citizen_login_mobile,
            timeout_ms=2_000,
        )
        return mobile is not None and not self._is_vehicle_search_ready()

    def _ensure_vehicle_search_ready(self) -> None:
        """
        Ensure the vehicle search form is available.

        The NRS citizen portal requires a one-time login (mobile + verification
        code, and OTP if prompted). The persistent browser profile retains the
        session so login is only needed once.
        """
        if self._is_vehicle_search_ready():
            return

        if self._is_citizen_login_page():
            self._wait_for_manual_citizen_login()
            if self._is_vehicle_search_ready():
                return

        # Fallback for legacy Parivahan landing pages
        clicked = click_first_visible(
            self.page,
            self._selectors.know_vehicle_link,
            timeout_ms=5_000,
        )
        if clicked:
            self.page.wait_for_load_state("domcontentloaded")
            logger.debug("Opened vehicle search form via navigation link.")

        if self._is_vehicle_search_ready():
            return

        if self._is_citizen_login_page():
            self._wait_for_manual_citizen_login()

        self._wait_for_vehicle_search_form()

    def _wait_for_manual_citizen_login(self) -> None:
        """Pause until the user completes citizen login in the browser."""
        print("\n" + "=" * 60)
        print("  CITIZEN LOGIN REQUIRED")
        print("  This portal requires a registered mobile number.")
        print("  1. Enter your mobile number in the browser")
        print("  2. Enter the verification code (CAPTCHA)")
        print("  3. Click 'Next' and complete OTP if prompted")
        print("  4. Wait until the vehicle search form appears")
        print("=" * 60)
        input("Complete login in browser, then press ENTER...")
        logger.info("User confirmed citizen login — checking for search form.")

    def _wait_for_vehicle_search_form(self, timeout_ms: int = 120_000) -> None:
        """Poll until the vehicle number input appears or timeout."""
        import time

        deadline = time.time() + (timeout_ms / 1000)
        while time.time() < deadline:
            if self._is_vehicle_search_ready():
                return
            time.sleep(0.5)

        raise ScraperError(
            "Vehicle search form not found. Complete citizen login in the browser "
            "or update selectors in config.py if the page layout changed."
        )

    def _vehicle_input_visible(self) -> bool:
        all_inputs = (
            self._selectors.vehicle_number_single
            + self._selectors.vehicle_number_part1
            + self._selectors.vehicle_number_part2
        )
        return find_first_visible(self.page, all_inputs, timeout_ms=3_000) is not None

    # ------------------------------------------------------------------
    # Per-vehicle workflow
    # ------------------------------------------------------------------

    def scrape_vehicle(self, vehicle_no: str) -> VehicleOutput:
        """
        Full scrape workflow for a single vehicle registration number.

        1. Fill vehicle number
        2. Detect CAPTCHA → pause for manual solve
        3. Extract all visible fields
        4. Save screenshot
        """
        logger.info("Processing vehicle: {}", vehicle_no)
        screenshot_path = self._settings.screenshots_dir / f"{sanitize_filename(vehicle_no)}.png"

        try:
            self._prepare_search_form()

            if not self._is_vehicle_search_ready():
                raise ScraperError(
                    "Vehicle search form is not available. "
                    "Complete citizen login in the browser and try again."
                )

            self._fill_vehicle_number(vehicle_no)

            if is_captcha_present(self.page, self._selectors):
                self._wait_for_manual_captcha(
                    "Enter the CAPTCHA in the browser, click **Vahan Search**, "
                    "wait until vehicle details appear, then press ENTER here."
                )

            self._ensure_results_loaded(vehicle_no)

            if page_contains_not_found(self.page, self._selectors):
                error = extract_visible_error(self.page, self._selectors)
                raise VehicleNotFoundError(error or "Vehicle record not found on portal.")

            print("  Extracting vehicle details from page...")
            raw_data = self._extract_with_timeout(vehicle_no)
            if not raw_data:
                raise ScraperError(
                    "No vehicle data could be extracted. The page layout may have changed."
                )

            print(f"  Extracted {len(raw_data)} field(s) from portal.")
            logger.info(
                "Captured {} portal field(s) for {}: {}",
                len(raw_data),
                vehicle_no,
                ", ".join(sorted(raw_data.keys())[:12])
                + ("..." if len(raw_data) > 12 else ""),
            )

            mapped = self._parser.map_to_output_fields(raw_data)

            if self._settings.screenshot_on_success:
                self._save_screenshot(screenshot_path)

            result = VehicleOutput.from_success(
                vehicle_no=vehicle_no,
                mapped_fields=mapped,
                raw_data=raw_data,
            )
            logger.info("Successfully scraped vehicle: {}", vehicle_no)
            return result

        except VehicleNotFoundError as exc:
            return self._handle_failure(vehicle_no, str(exc), screenshot_path, is_error=True)
        except PlaywrightTimeoutError as exc:
            return self._handle_failure(
                vehicle_no,
                f"Page timeout: {exc}",
                self._settings.screenshots_dir / f"error_{sanitize_filename(vehicle_no)}.png",
                is_error=True,
            )
        except ScraperError as exc:
            return self._handle_failure(
                vehicle_no,
                str(exc),
                self._settings.screenshots_dir / f"error_{sanitize_filename(vehicle_no)}.png",
                is_error=True,
            )
        except Exception as exc:
            logger.exception("Unexpected error for {}: {}", vehicle_no, exc)
            return self._handle_failure(
                vehicle_no,
                f"Unexpected error: {exc}",
                self._settings.screenshots_dir / f"error_{sanitize_filename(vehicle_no)}.png",
                is_error=True,
            )

    def _handle_failure(
        self,
        vehicle_no: str,
        message: str,
        screenshot_path: Path,
        is_error: bool,
    ) -> VehicleOutput:
        logger.error("Failed to scrape {}: {}", vehicle_no, message)
        if is_error and self._settings.screenshot_on_error:
            self._save_screenshot(screenshot_path)
        return VehicleOutput.from_failure(vehicle_no, message)

    def _prepare_search_form(self) -> None:
        """Ensure we are on the search form, clearing previous state if needed."""
        if not self._is_vehicle_search_ready():
            self._navigate_to_portal()

        clicked = click_first_visible(
            self.page,
            self._selectors.clear_button,
            timeout_ms=2_000,
        )
        if clicked:
            logger.debug("Cleared previous search form.")
            self.page.wait_for_load_state("domcontentloaded")

    def _fill_vehicle_number(self, vehicle_no: str) -> None:
        """Fill vehicle number using single-field or split-field strategy."""
        # Strategy 1: single input field
        filled = fill_first_visible(
            self.page,
            self._selectors.vehicle_number_single,
            vehicle_no,
        )
        if filled:
            logger.debug("Filled single vehicle number field.")
            return

        # Strategy 2: split fields (prefix + last 4 digits)
        prefix, suffix = split_vehicle_number(vehicle_no)
        part1 = fill_first_visible(self.page, self._selectors.vehicle_number_part1, prefix)
        part2 = fill_first_visible(self.page, self._selectors.vehicle_number_part2, suffix)

        if part1 and part2:
            logger.debug("Filled split vehicle number fields: {} | {}", prefix, suffix)
            return

        raise ScraperError(
            "Could not locate vehicle number input field(s). "
            "Update selectors in config.py if VAHAN changed the form layout."
        )

    def _wait_for_manual_captcha(self, instructions: str | None = None) -> None:
        """Pause until the user solves CAPTCHA and submits the search in the browser."""
        detail = instructions or (
            "Solve the CAPTCHA, click Vahan Search, then press ENTER."
        )
        print("\n" + "=" * 60)
        print("  CAPTCHA — ACTION REQUIRED IN BROWSER")
        print(f"  {detail}")
        print("=" * 60)
        input("Press ENTER when vehicle details are visible in the browser...")
        logger.info("User confirmed search submitted — checking for results.")

    def _ensure_results_loaded(self, vehicle_no: str) -> None:
        """
        Wait for vehicle results after CAPTCHA/submit.

        Uses fast polling with terminal feedback. Falls back to auto-click
        search or a second manual prompt if results are not detected.
        """
        import time

        print(f"\nChecking results for {vehicle_no}...")

        # Brief pause for AJAX after user pressed ENTER
        time.sleep(1.0)

        if self._has_result_content(fast=True):
            logger.info("Results already visible for {}.", vehicle_no)
            return

        print("  Results not visible yet — clicking Vahan Search...")
        self._submit_search()

        if self._wait_for_results(timeout_ms=20_000, show_progress=True):
            return

        print("\n" + "=" * 60)
        print("  RESULTS NOT DETECTED AUTOMATICALLY")
        print("  In the browser:")
        print("    1. Confirm the vehicle number is filled")
        print("    2. Enter the CAPTCHA and click **Vahan Search**")
        print("    3. Wait until Owner Name / Registration details appear")
        print("=" * 60)
        input("Press ENTER when vehicle details are visible...")
        logger.info("User confirmed results visible for {}.", vehicle_no)

        if not self._has_result_content(fast=True):
            if page_contains_not_found(self.page, self._selectors, fast=True):
                return
            raise PageTimeoutError(
                "Vehicle details still not detected. "
                "Check the browser — the registration number may be invalid "
                "or the page layout may have changed."
            )

    def _submit_search(self) -> None:
        """Click the Vahan Search button (short timeouts to avoid hanging)."""
        clicked = click_first_visible(
            self.page,
            self._selectors.submit_button,
            timeout_ms=1_500,
        )
        if clicked:
            logger.info("Clicked Vahan Search button.")
            import time

            time.sleep(1.5)
        else:
            logger.warning("Vahan Search button not found — click it manually in the browser.")

    def _wait_for_results(
        self,
        timeout_ms: int = 30_000,
        *,
        show_progress: bool = False,
    ) -> bool:
        """Poll until result content or a not-found message appears. Returns True if found."""
        import time

        start = time.time()
        deadline = start + (timeout_ms / 1000)
        last_msg = 0.0

        while time.time() < deadline:
            if self._has_result_content(fast=True):
                elapsed = int(time.time() - start)
                logger.info("Vehicle results detected ({}s).", elapsed)
                if show_progress:
                    print(f"  Results loaded ({elapsed}s).")
                return True
            if page_contains_not_found(self.page, self._selectors, fast=True):
                return True

            elapsed = time.time() - start
            if show_progress and elapsed - last_msg >= 3:
                print(f"  Waiting for results... ({int(elapsed)}s)")
                last_msg = elapsed
            time.sleep(0.3)

        return False

    def _has_result_content(self, *, fast: bool = False) -> bool:
        """Return True when vehicle detail fields are visible on the page."""
        panel_timeout = 300 if fast else 1_000
        body_timeout = 1_500 if fast else 3_000

        # Fast path: NRS result panels
        for panel_id in ("rcDetailsPanel", "resultPanel"):
            try:
                panel = self.page.locator(f"#{panel_id}").first
                if panel.is_visible(timeout=panel_timeout):
                    text = panel.inner_text(timeout=body_timeout).strip()
                    if self._text_looks_like_vehicle_data(text):
                        return True
            except Exception:
                continue

        # NRS citizen page: results are in main body (not always in named panels)
        try:
            body = self.page.locator("body").inner_text(timeout=body_timeout)
            if self._text_looks_like_vehicle_data(body):
                return True
        except Exception:
            pass

        if fast:
            return False

        # Body text fallback only when panels are not matched
        try:
            body = self.page.locator("body").inner_text(timeout=body_timeout).lower()
            if self._text_looks_like_vehicle_data(body):
                return True
        except Exception:
            pass

        # Slower fallback selectors
        for selector in self._selectors.result_container:
            try:
                loc = self.page.locator(selector).first
                if loc.is_visible(timeout=500):
                    text = loc.inner_text(timeout=2_000).strip()
                    if self._text_looks_like_vehicle_data(text):
                        return True
            except Exception:
                continue
        return False

    @staticmethod
    def _text_looks_like_vehicle_data(text: str) -> bool:
        """True when text contains multiple vehicle-detail field indicators."""
        lowered = text.lower()
        indicators = (
            "owner name",
            "registration date",
            "registration no",
            "rc status",
            "vehicle class",
            "fuel:",
            "fuel type",
            "emission norms",
            "insurance details",
            "permit details",
            "fitness/regn",
            "mv tax",
            "maker model",
            "chasi no",
            "chassis no",
            "engine no",
        )
        hits = sum(1 for ind in indicators if ind in lowered)
        return hits >= 2 or "rc status" in lowered and "owner name" in lowered

    def _extract_with_timeout(self, vehicle_no: str) -> dict[str, str]:
        """Run parser with a reduced Playwright timeout so extraction cannot hang."""
        original_timeout = self._settings.page_timeout_ms
        try:
            self.page.context.set_default_timeout(5_000)
            return self._parser.extract_raw_data(self.page)
        except PlaywrightTimeoutError as exc:
            logger.warning("Extraction timed out for {}: {}", vehicle_no, exc)
            return {}
        finally:
            self.page.context.set_default_timeout(original_timeout)

    def _save_screenshot(self, path: Path) -> None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.page.screenshot(path=str(path), full_page=True)
            logger.debug("Screenshot saved: {}", path)
        except Exception as exc:
            logger.warning("Could not save screenshot {}: {}", path, exc)


class ScrapeOrchestrator:
    """
    Coordinates sequential vehicle processing with checkpointing and delays.

    Separated from VahanScraper to keep browser logic independent from
    batch orchestration concerns (Single Responsibility).
    """

    def __init__(
        self,
        scraper: VahanScraper,
        excel_handler: ExcelHandler,
        checkpoint_manager: "CheckpointManager",
        settings: Settings,
    ) -> None:
        self._scraper = scraper
        self._excel = excel_handler
        self._checkpoint = checkpoint_manager
        self._settings = settings

    def run(self, start_row: int = 0) -> None:
        """Process all vehicles sequentially from start_row onward."""
        vehicles = self._excel.read_vehicles()
        total = len(vehicles)

        if start_row >= total:
            logger.info("All vehicles already processed (start_row={}).", start_row)
            return

        logger.info(
            "Starting batch scrape: {} vehicle(s), beginning at row {}.",
            total - start_row,
            start_row + 1,
        )

        self._scraper.start()

        try:
            for vehicle in vehicles:
                if vehicle.row_index < start_row:
                    continue

                result = self._scraper.scrape_vehicle(vehicle.vehicle_no)
                self._excel.append_result(result)

                success = result.status == ScrapeStatus.SUCCESS
                self._checkpoint.update_after_vehicle(
                    row_index=vehicle.row_index,
                    vehicle_no=vehicle.vehicle_no,
                    success=success,
                )

                # Random delay between vehicles (skip after last)
                if vehicle.row_index < vehicles[-1].row_index:
                    random_delay(
                        self._settings.min_delay_seconds,
                        self._settings.max_delay_seconds,
                    )
        finally:
            self._scraper.stop()
            logger.info("Batch scrape finished. Results saved to {}", self._excel.output_file)
