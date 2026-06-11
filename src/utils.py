"""
Shared utility helpers.
"""

from __future__ import annotations

import random
import re
import time
from typing import TYPE_CHECKING

from loguru import logger

if TYPE_CHECKING:
    from playwright.sync_api import Locator, Page

from config import VahanSelectors


def normalise_label(label: str) -> str:
    """Lowercase, strip punctuation, collapse whitespace for label matching."""
    cleaned = re.sub(r"[^\w\s/]", "", label.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def split_vehicle_number(vehicle_no: str) -> tuple[str, str]:
    """
    Split an Indian registration number into prefix and last-4-digits.

    VAHAN portal typically expects:
      - Field 1: everything except the last 4 characters (e.g. DL1AB)
      - Field 2: last 4 characters (e.g. 1234)
    """
    cleaned = vehicle_no.strip().upper().replace(" ", "").replace("-", "")
    if len(cleaned) <= 4:
        return "", cleaned
    return cleaned[:-4], cleaned[-4:]


def random_delay(min_seconds: float, max_seconds: float) -> None:
    """Sleep for a random duration to reduce bot-detection risk."""
    delay = random.uniform(min_seconds, max_seconds)
    logger.debug("Random delay: {:.2f}s", delay)
    time.sleep(delay)


def sanitize_filename(value: str) -> str:
    """Make a string safe for use as a screenshot filename."""
    return re.sub(r"[^\w\-]", "_", value.strip().upper())


def find_first_visible(page: Page, selectors: list[str], timeout_ms: int = 5_000) -> Locator | None:
    """
    Try each selector in order; return the first visible matching locator.

    Returns None when no selector matches within the per-selector timeout.
    """
    for selector in selectors:
        try:
            locator = page.locator(selector).first
            locator.wait_for(state="visible", timeout=timeout_ms)
            return locator
        except Exception:
            continue
    return None


def click_first_visible(page: Page, selectors: list[str], timeout_ms: int = 5_000) -> bool:
    """Click the first visible element matching any of the given selectors."""
    locator = find_first_visible(page, selectors, timeout_ms)
    if locator is None:
        return False
    locator.click()
    return True


def fill_first_visible(
    page: Page,
    selectors: list[str],
    value: str,
    timeout_ms: int = 5_000,
) -> bool:
    """Fill the first visible input matching any of the given selectors."""
    locator = find_first_visible(page, selectors, timeout_ms)
    if locator is None:
        return False
    locator.click()
    locator.fill(value)
    return True


def is_captcha_present(page: Page, selectors: VahanSelectors) -> bool:
    """Return True when a CAPTCHA input or image is visible on the page."""
    for selector in selectors.captcha_input + selectors.captcha_image:
        try:
            if page.locator(selector).first.is_visible(timeout=1_000):
                return True
        except Exception:
            continue
    return False


def page_contains_not_found(
    page: Page,
    selectors: VahanSelectors,
    *,
    fast: bool = False,
) -> bool:
    """Check page text and error elements for 'vehicle not found' indicators."""
    body_timeout = 1_500 if fast else 5_000
    try:
        body_text = page.locator("body").inner_text(timeout=body_timeout).lower()
    except Exception:
        body_text = ""

    for pattern in selectors.not_found_text_patterns:
        if pattern in body_text:
            return True

    err_timeout = 200 if fast else 500
    for selector in selectors.error_message:
        try:
            if page.locator(selector).first.is_visible(timeout=err_timeout):
                return True
        except Exception:
            continue
    return False


def extract_visible_error(page: Page, selectors: VahanSelectors) -> str | None:
    """Return the first visible error message text, if any."""
    for selector in selectors.error_message:
        try:
            locator = page.locator(selector).first
            if locator.is_visible(timeout=500):
                text = locator.inner_text().strip()
                if text:
                    return text
        except Exception:
            continue
    return None
