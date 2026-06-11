"""
Centralized configuration for the VAHAN vehicle scraper.

All URLs, timeouts, selectors, and field mappings live here so layout
changes on the VAHAN portal require updates in one place only.
"""

from __future__ import annotations  # noqa: I001

from pathlib import Path
from typing import Final

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# ---------------------------------------------------------------------------
# Project paths (resolved relative to this file)
# ---------------------------------------------------------------------------
PROJECT_ROOT: Final[Path] = Path(__file__).resolve().parent
DATA_DIR: Final[Path] = PROJECT_ROOT / "data"
LOGS_DIR: Final[Path] = PROJECT_ROOT / "logs"
SCREENSHOTS_DIR: Final[Path] = PROJECT_ROOT / "screenshots"
BROWSER_PROFILE_DIR: Final[Path] = PROJECT_ROOT / "browser_profile"
CHECKPOINT_FILE: Final[Path] = PROJECT_ROOT / "checkpoint.json"
INPUT_FILE: Final[Path] = DATA_DIR / "input.xlsx"
OUTPUT_FILE: Final[Path] = DATA_DIR / "output.xlsx"
LOG_FILE: Final[Path] = LOGS_DIR / "scraper.log"


class VahanSelectors(BaseModel):
    """
    CSS / text selectors for the VAHAN NRS Citizen Vehicle Search portal.

    Portal: vahan.parivahan.gov.in/nrservices/faces/user/citizen/searchstatus.xhtml

    Each interaction target is a *list* of fallback selectors. The scraper
    tries them in order until one matches.  When VAHAN changes its layout,
    add or reorder entries here — nowhere else in the codebase.
    """

    # --- Citizen login (required before vehicle search) ---------------------
    citizen_login_mobile: list[str] = Field(
        default=[
            'input[name="TfMOBILENO"]',
            'input[id="TfMOBILENO"]',
        ],
        description="Mobile number field on the citizen login gate.",
    )
    citizen_login_captcha: list[str] = Field(
        default=[
            'input[name="txt_ALPHA_NUMERIC"]',
            'input[id="txt_ALPHA_NUMERIC"]',
        ],
        description="Verification code on the citizen login gate.",
    )
    citizen_login_submit: list[str] = Field(
        default=[
            'button#btRtoLogin',
            'button[name="btRtoLogin"]',
            'button:has-text("Next")',
        ],
        description="Next button on the citizen login gate.",
    )

    # --- Navigation (legacy / fallback portals only) ------------------------
    know_vehicle_link: list[str] = Field(
        default=[
            'a:has-text("Know your Vehicle Details")',
            'a:has-text("Know Your Vehicle Details")',
        ],
        description="Link on landing pages that opens the vehicle search form.",
    )

    # --- Vehicle number inputs ----------------------------------------------
    # NRS citizen portal uses a single field: regn_no1_exact
    vehicle_number_single: list[str] = Field(
        default=[
            'input[name="regn_no1_exact"]',
            'input[id="regn_no1_exact"]',
            'input[name*="regn_no"]',
            'input[id*="regn_no"]',
            'input[placeholder*="Registration"]',
            'input[placeholder*="Vehicle"]',
        ],
        description="Single-field vehicle number input.",
    )
    vehicle_number_part1: list[str] = Field(
        default=[
            'input[name="form_rcdl:tf_reg_no1"]',
            'input[id="form_rcdl:tf_reg_no1"]',
            'input[name*="tf_reg_no1"]',
        ],
        description="First part of split registration number input.",
    )
    vehicle_number_part2: list[str] = Field(
        default=[
            'input[name="form_rcdl:tf_reg_no2"]',
            'input[id="form_rcdl:tf_reg_no2"]',
            'input[name*="tf_reg_no2"]',
        ],
        description="Last 4 digits of split registration number input.",
    )

    # --- CAPTCHA ------------------------------------------------------------
    captcha_input: list[str] = Field(
        default=[
            'input[name="txt_ALPHA_NUMERIC"]',
            'input[id="txt_ALPHA_NUMERIC"]',
            'input[name*="Captcha"]',
            'input[id*="Captcha"]',
            'input[name*="captcha"]',
            'input[placeholder*="Verification"]',
            'input[placeholder*="Captcha"]',
        ],
        description="CAPTCHA / verification code input field.",
    )
    captcha_image: list[str] = Field(
        default=[
            'img[src*="cap_img"]',
            'img[src*="cap_img.jsp"]',
            'img[id*="Captcha"]',
            'img[src*="captcha"]',
            'img[src*="Captcha"]',
        ],
        description="CAPTCHA image element (used for detection).",
    )

    # --- Actions ------------------------------------------------------------
    submit_button: list[str] = Field(
        default=[
            'button:has-text("Vahan Search")',
            'input[value="Vahan Search"]',
            'span:has-text("Vahan Search")',
            'button:has-text("Search Vehicle")',
            '#masterLayout button[type="submit"]',
            'form button[type="submit"]',
            'button[type="submit"]',
        ],
        description="Button that submits the vehicle search form.",
    )
    clear_button: list[str] = Field(
        default=[
            'button:has-text("Clear")',
            'button:has-text("Reset")',
            'input[value="Clear"]',
        ],
        description="Optional clear/reset button between searches.",
    )

    # --- Results ------------------------------------------------------------
    result_container: list[str] = Field(
        default=[
            "#rcDetailsPanel",
            "#resultPanel",
            '[id="rcDetailsPanel"]',
            '[id="resultPanel"]',
            "#form_rcdl\\:pnl_show",
            '[id*="pnl_show"]',
            '[id*="pg_show"]',
            ".ui-panel-content",
            "table.ui-panelgrid",
            "div.result-panel",
            '[class*="vehicle-detail"]',
            '[class*="rc-detail"]',
        ],
        description="Container that wraps scraped vehicle details.",
    )
    result_table_rows: list[str] = Field(
        default=[
            "table tr",
            ".ui-panelgrid tr",
            ".ui-datatable tr",
            "div.row",
            "dl",
        ],
        description="Row-level selectors used by the parser inside the result container.",
    )

    # --- Error / not-found indicators ---------------------------------------
    error_message: list[str] = Field(
        default=[
            ".ui-messages-error",
            ".ui-message-error",
            '[class*="error-message"]',
            '[role="alert"]',
            ".alert-danger",
            "text=Record not found",
            "text=No record found",
            "text=Invalid Registration Number",
            "text=Vehicle details not found",
        ],
        description="Elements or text patterns indicating a search failure.",
    )
    not_found_text_patterns: list[str] = Field(
        default=[
            "record not found",
            "no record found",
            "invalid registration",
            "vehicle details not found",
            "no data found",
            "does not exist",
            "details not available",
            "not available in national register",
            "registration number not found",
        ],
        description="Lowercase substrings that signal 'vehicle not found' in page text.",
    )


# Maps normalised raw field labels (from the portal) to output column names.
# Add new portal labels here — unmapped fields still land in raw_data JSON.
FIELD_MAPPING: Final[dict[str, str]] = {
    # Registration
    "registration no": "vehicle_no",
    "registration number": "vehicle_no",
    "regn no": "vehicle_no",
    "regn number": "vehicle_no",
    "vehicle registration no": "vehicle_no",
    "registration date": "registration_date",
    "reg date": "registration_date",
    "date of registration": "registration_date",
    "registration valid upto": "registration_valid_upto",
    "registration valid up to": "registration_valid_upto",
    "rc expiry date": "registration_valid_upto",
    # Owner
    "owner name": "owner_name",
    "registered owner": "owner_name",
    "name of owner": "owner_name",
    "owner": "owner_name",
    "son/wife/daughter of": "owner_father_name",
    "son wife daughter of": "owner_father_name",
    "father name": "owner_father_name",
    "s/w/d of": "owner_father_name",
    "swd of": "owner_father_name",
    "present address": "present_address",
    "current address": "present_address",
    "permanent address": "permanent_address",
    # RTO / authority
    "registering authority": "registering_authority",
    "rto name": "rto_name",
    "rto": "rto_name",
    "office name": "rto_name",
    "state": "state",
    "state name": "state",
    # Vehicle identity
    "vehicle class": "vehicle_class",
    "class of vehicle": "vehicle_class",
    "vehicle category": "vehicle_category",
    "category": "vehicle_category",
    "vehicle type": "vehicle_type",
    "type of vehicle": "vehicle_type",
    "chassis no": "chassis_no",
    "chassis number": "chassis_no",
    "chasi no": "chassis_no",
    "chasi number": "chassis_no",
    "engine no": "engine_no",
    "engine number": "engine_no",
    "maker model": "maker_model",
    "maker/model": "maker_model",
    "maker / model": "maker_model",
    "make model": "maker_model",
    "manufacturer": "manufacturer",
    "manufacturer name": "manufacturer",
    "maker": "manufacturer",
    "model": "model",
    "model name": "model",
    "model number": "model",
    "body type": "body_type",
    "type of body": "body_type",
    "fuel type": "fuel_type",
    "fuel": "fuel_type",
    "color": "color",
    "colour": "color",
    "vehicle color": "color",
    "vehicle colour": "color",
    # Capacity / weight
    "seating capacity": "seating_capacity",
    "seat capacity": "seating_capacity",
    "standing capacity": "standing_capacity",
    "sleeper capacity": "sleeper_capacity",
    "unladen weight": "unladen_weight",
    "laden weight": "gross_vehicle_weight",
    "gross vehicle weight": "gross_vehicle_weight",
    "gvw": "gross_vehicle_weight",
    # Emission / norms
    "norms type": "norms_type",
    "emission norms": "emission_norms",
    "emission norm": "emission_norms",
    "vehicle emission standard": "emission_norms",
    # Finance
    "financier": "financier",
    "financer": "financier",
    "hypothecation": "financier",
    "financing": "financier",
    # Insurance
    "insurance company": "insurance_company",
    "insurance comp": "insurance_company",
    "insurer": "insurance_company",
    "insurance policy no": "insurance_policy_no",
    "insurance policy number": "insurance_policy_no",
    "policy no": "insurance_policy_no",
    "insurance valid upto": "insurance_valid_upto",
    "insurance validity": "insurance_valid_upto",
    "insurance valid up to": "insurance_valid_upto",
    # Fitness / tax / pollution
    "fitness valid upto": "fitness_valid_upto",
    "fitness validity": "fitness_valid_upto",
    "fitness valid up to": "fitness_valid_upto",
    "fitness upto": "fitness_valid_upto",
    "fitness certificate valid upto": "fitness_valid_upto",
    "tax valid upto": "tax_valid_upto",
    "motor vehicle tax valid upto": "tax_valid_upto",
    "mv tax valid upto": "tax_valid_upto",
    "road tax valid upto": "tax_valid_upto",
    "pollution valid upto": "pollution_valid_upto",
    "pucc valid upto": "pollution_valid_upto",
    "pucc validity": "pollution_valid_upto",
    "puc valid upto": "pollution_valid_upto",
    "pollution under control": "pollution_valid_upto",
    "pucc no": "pucc_no",
    "pucc number": "pucc_no",
    "puc certificate no": "pucc_no",
    # Permit
    "permit no": "permit_no",
    "permit number": "permit_no",
    "permit type": "permit_type",
    "permit valid upto": "permit_valid_upto",
    "permit validity": "permit_valid_upto",
    "permit valid up to": "permit_valid_upto",
    "national permit no": "national_permit_no",
    "national permit number": "national_permit_no",
    "national permit valid upto": "national_permit_valid_upto",
    "national permit validity": "national_permit_valid_upto",
    # NRS citizen portal — RC Status block
    "status": "rc_status",
    "rc status": "rc_status",
    "registration certificate status": "rc_status",
    "vehicle status": "vehicle_status",
    "status as on": "vehicle_status",
    "fitness/regn": "fitness_valid_upto",
    "fitness regn": "fitness_valid_upto",
    "mv tax": "tax_valid_upto",
    "pucc": "pollution_valid_upto",
    "financed": "financier",
    "valid upto": "permit_valid_upto",
    "company": "insurance_company",
    "validity": "insurance_valid_upto",
    "national permit": "permit_type",
    "cng hydro testing certificates": "cng_certificates",
}

# UI / navigation labels to ignore during text-based extraction
EXTRACTION_NOISE_LABELS: Final[frozenset[str]] = frozenset({
    "mobile number",
    "verification code",
    "create account",
    "next",
    "home",
    "parivahan",
    "contact us",
    "citizen login",
    "know your vehicle details",
    "skip main content",
    "skip navigation",
    "english",
    "ministry of road transport highways",
    "government of india",
    "powered by national informatics centre",
    "copyright",
    "vahan search",
    "search vehicle",
    "welcome guest",
})

# Ordered list of columns written to output.xlsx
OUTPUT_COLUMNS: Final[list[str]] = [
    "vehicle_no",
    "owner_name",
    "owner_father_name",
    "present_address",
    "permanent_address",
    "registration_date",
    "registration_valid_upto",
    "registering_authority",
    "rto_name",
    "state",
    "vehicle_class",
    "vehicle_category",
    "vehicle_type",
    "chassis_no",
    "engine_no",
    "maker_model",
    "manufacturer",
    "model",
    "body_type",
    "fuel_type",
    "color",
    "seating_capacity",
    "standing_capacity",
    "sleeper_capacity",
    "unladen_weight",
    "gross_vehicle_weight",
    "norms_type",
    "emission_norms",
    "financier",
    "insurance_company",
    "insurance_policy_no",
    "insurance_valid_upto",
    "fitness_valid_upto",
    "tax_valid_upto",
    "pollution_valid_upto",
    "pucc_no",
    "permit_no",
    "permit_type",
    "permit_valid_upto",
    "national_permit_no",
    "national_permit_valid_upto",
    "rc_status",
    "vehicle_status",
    "cng_certificates",
    "status",
    "error_message",
    "scraped_at",
    "raw_data",
]

INPUT_COLUMN: Final[str] = "vehicle_no"


class Settings(BaseSettings):
    """Application settings loaded from environment / .env file."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Portal — VAHAN NRS Citizen Vehicle Search
    vahan_url: str = Field(
        default=(
            "https://vahan.parivahan.gov.in/nrservices/faces/user/citizen/searchstatus.xhtml"
        ),
        description="VAHAN NRS citizen vehicle search page URL.",
    )
    vahan_fallback_url: str = Field(
        default="https://vahan.parivahan.gov.in/nrservices/faces/user/searchstatus.xhtml",
        description="Fallback NRS search URL if the citizen page is unreachable.",
    )

    # Browser
    headless: bool = Field(default=False, description="Run browser in headless mode.")
    browser_slow_mo: int = Field(default=100, description="Slow-motion delay in ms.")
    viewport_width: int = Field(default=1280)
    viewport_height: int = Field(default=900)
    page_timeout_ms: int = Field(default=60_000, description="Default page timeout.")
    navigation_timeout_ms: int = Field(default=90_000)

    # Scraping behaviour
    min_delay_seconds: float = Field(default=2.0)
    max_delay_seconds: float = Field(default=5.0)
    screenshot_on_success: bool = Field(default=True)
    screenshot_on_error: bool = Field(default=True)

    # Paths (overridable via env)
    input_file: Path = Field(default=INPUT_FILE)
    output_file: Path = Field(default=OUTPUT_FILE)
    checkpoint_file: Path = Field(default=CHECKPOINT_FILE)
    browser_profile_dir: Path = Field(default=BROWSER_PROFILE_DIR)
    screenshots_dir: Path = Field(default=SCREENSHOTS_DIR)
    log_file: Path = Field(default=LOG_FILE)

    # Input validation
    vehicle_no_min_length: int = Field(default=6)
    vehicle_no_max_length: int = Field(default=12)

    @property
    def selectors(self) -> VahanSelectors:
        """Return the selector configuration (not env-driven by default)."""
        return VahanSelectors()


def get_settings() -> Settings:
    """Factory for Settings — enables dependency injection in tests."""
    return Settings()
