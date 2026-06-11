"""
HTML page parser — extracts every field from the VAHAN NRS citizen results page.

Primary strategy: parse the visible page text using the known NRS citizen layout
(RC Status block, Validity, Insurance, Permit, CNG table). Fast JS is used only
for supplementary table data.
"""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING

from loguru import logger

from config import EXTRACTION_NOISE_LABELS, FIELD_MAPPING, VahanSelectors
from src.utils import normalise_label

if TYPE_CHECKING:
    from playwright.sync_api import Locator, Page

_VEHICLE_RE = re.compile(r"^[A-Z]{2}\d{1,2}[A-Z]{1,3}\d{1,4}$", re.IGNORECASE)

# Page text trimmed before this footer marker
_FOOTER_MARKERS: tuple[str, ...] = (
    "Terms Of Uses",
    "Terms of Use",
    "*If Insurance/PUCC validity",
    "Powered by National Informatics Centre",
)

_CNG_HEADERS = (
    "si.no",
    "testing company",
    "certificate no",
    "test date",
    "next test due",
)


class VahanResultParser:
    """Extract and normalise all vehicle details from a Playwright page."""

    def __init__(self, selectors: VahanSelectors) -> None:
        self._selectors = selectors

    def extract_raw_data(self, page: Page) -> dict[str, str]:
        """Collect every key-value pair from the NRS citizen vehicle result page."""
        raw: dict[str, str] = {}

        # Primary: NRS citizen layout (matches real portal page structure)
        logger.debug("Parser: NRS citizen layout extraction...")
        self._merge(raw, self._extract_nrs_citizen_page(page))

        # Supplement: JS table pass on result panels (if present)
        if len(raw) < 5:
            logger.debug("Parser: JS supplementary extraction...")
            self._merge(raw, self._extract_cng_table_js(page))
            self._merge(raw, self._extract_via_javascript(page))

        raw = {k: v for k, v in raw.items() if not self._is_noise_label(k)}

        logger.info("Extracted {} field(s) from vehicle result page.", len(raw))
        for label in sorted(raw):
            preview = raw[label][:80] + "..." if len(raw[label]) > 80 else raw[label]
            logger.debug("  {} = {}", label, preview)

        return raw

    def map_to_output_fields(self, raw_data: dict[str, str]) -> dict[str, str]:
        """Map raw portal labels to standardised output column names."""
        mapped: dict[str, str] = {}
        used_columns: set[str] = set()

        for label, value in raw_data.items():
            if label == "CNG Hydro Testing Certificates":
                mapped["cng_certificates"] = value
                used_columns.add("cng_certificates")
                continue
            column = self._resolve_column(label)
            if column and column not in used_columns:
                mapped[column] = self._clean_value(value)
                used_columns.add(column)

        return mapped

    def raw_data_to_json(self, raw_data: dict[str, str]) -> str:
        return json.dumps(raw_data, ensure_ascii=False, indent=2)

    # ------------------------------------------------------------------
    # NRS citizen page (primary)
    # ------------------------------------------------------------------

    def _extract_nrs_citizen_page(self, page: Page) -> dict[str, str]:
        """Get main page text (footer stripped) and parse the citizen results layout."""
        try:
            text: str = page.evaluate(
                """() => {
                    const markers = [
                        'Terms Of Uses', 'Terms of Use',
                        '*If Insurance/PUCC validity',
                        'Powered by National Informatics Centre'
                    ];
                    let t = document.body.innerText || '';
                    for (const m of markers) {
                        const idx = t.indexOf(m);
                        if (idx > 50) { t = t.substring(0, idx); break; }
                    }
                    return t;
                }"""
            )
            return self._parse_nrs_citizen_layout(text)
        except Exception as exc:
            logger.warning("NRS citizen page extraction failed: {}", exc)
            return {}

    def _parse_nrs_citizen_layout(self, text: str) -> dict[str, str]:
        """
        Parse the VAHAN NRS citizen 'Know Your Vehicle Details' result page.

        Handles the layout:
          RC Status → reg no, status, class, fuel, norms, model, maker, RTO
          Owner Name / Registration Date
          Validity → Fitness/REGN, MV Tax, PUCC
          Insurance Details → Company, Validity, Policy No
          Permit Details → type, Permit No, Valid upto, Financed
          CNG Hydro Testing table
        """
        data: dict[str, str] = {}

        for marker in _FOOTER_MARKERS:
            idx = text.find(marker)
            if idx > 50:
                text = text[:idx]

        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        section = "header"
        i = 0
        saw_rc_status = False

        while i < len(lines):
            line = lines[i]
            lower = line.lower()

            if lower in {"logout", "rc status"}:
                saw_rc_status = True
                section = "rc_summary"
                i += 1
                continue

            if lower == "validity":
                section = "validity"
                i += 1
                continue

            if lower == "insurance details":
                section = "insurance"
                i += 1
                continue

            if lower == "permit details":
                section = "permit"
                i += 1
                continue

            if "cng hydro testing" in lower:
                cng_rows, consumed = self._parse_cng_table(lines[i + 1 :])
                if cng_rows:
                    data["CNG Hydro Testing Certificates"] = json.dumps(
                        cng_rows, ensure_ascii=False
                    )
                i += 1 + consumed
                break

            # National permit type line e.g. "National Permit [MEDIUM GOODS (NP)]"
            if section == "permit" and "permit" in lower and "[" in line:
                data["Permit Type"] = line
                i += 1
                continue

            # Inline key: value
            if ":" in line and not line.rstrip().endswith(":"):
                key, value = self._split_colon_pair(line)
                if key and value:
                    self._store_field(data, section, key, value)
                i += 1
                continue

            # Label on one line, value on the next (e.g. "Owner Name:")
            if line.rstrip().endswith(":") and i + 1 < len(lines):
                key = line.rstrip()[:-1].strip()
                value = lines[i + 1].strip()
                if value and not value.endswith(":"):
                    self._store_field(data, section, key, value)
                    i += 2
                    continue

            # Standalone vehicle registration number
            cleaned_reg = line.replace(" ", "").replace("-", "").upper()
            if _VEHICLE_RE.match(cleaned_reg):
                data["Registration No"] = cleaned_reg
                section = "rc_summary"
                i += 1
                continue

            # Unlabeled RC summary lines (class, model, manufacturer, RTO)
            if section == "rc_summary" and saw_rc_status:
                self._classify_rc_summary_line(line, data)

            i += 1

        return data

    def _store_field(
        self,
        data: dict[str, str],
        section: str,
        key: str,
        value: str,
    ) -> None:
        """Store a field using section context for ambiguous labels."""
        key = key.strip()
        value = self._clean_value(value)
        if not value or value == "N/A":
            return

        # Section-scoped keys (portal repeats labels like Company / Validity)
        if section == "insurance":
            if key.lower() == "company":
                data["Insurance Company"] = value
                return
            if key.lower() == "validity":
                data["Insurance Validity"] = value
                return
            if key.lower() in {"policy no", "policy number"}:
                data["Insurance Policy No"] = value
                return

        if section == "permit":
            if key.lower() in {"permit no", "permit number"}:
                data["Permit No"] = value
                return
            if key.lower() in {"valid upto", "valid up to", "validity"}:
                data["Permit Valid Upto"] = value
                return
            if key.lower() == "financed":
                data["Financed"] = value
                return

        if section == "validity":
            if key.lower() in {"fitness/regn", "fitness/regn", "fitness regn"}:
                data["Fitness/REGN"] = value
                return
            if key.lower() == "mv tax":
                data["MV Tax"] = value
                return
            if key.lower() == "pucc":
                data["PUCC"] = value
                return

        if section in {"header", "rc_summary"} and key.lower() == "status":
            data["Status"] = value
            return

        if key.lower() == "fuel":
            data["Fuel"] = value
            return

        if key.lower() in {"emission norms", "emission norm"}:
            data["Emission norms"] = value
            return

        data[key] = value

    @staticmethod
    def _classify_rc_summary_line(line: str, data: dict[str, str]) -> None:
        """Classify unlabeled lines in the RC Status summary block."""
        upper = line.upper()

        if re.search(r"\b(LTD|PVT|LIMITED|MOTORS)\b", upper):
            data.setdefault("Manufacturer", line)
            return

        if re.search(r"CARRIER|\([A-Z]{2,5}\)", line, re.IGNORECASE):
            data.setdefault("Vehicle Class", line)
            return

        if "/" in line and ("," in line or "ROAD" in upper or "VIU" in upper or "RTO" in upper):
            data.setdefault("Registering Authority", line)
            return

        if re.match(r"^[A-Z0-9][A-Z0-9\s.\-/]{4,}$", line, re.IGNORECASE):
            if "Model" not in data and "Manufacturer" not in data:
                data.setdefault("Model", line)

    def _parse_cng_table(self, lines: list[str]) -> tuple[list[dict[str, str]], int]:
        """Parse CNG Hydro Testing Certificate tabular rows."""
        rows: list[dict[str, str]] = []
        headers: list[str] = []
        consumed = 0

        for idx, line in enumerate(lines):
            lower = line.lower()
            if any(h in lower for h in _CNG_HEADERS):
                headers = re.split(r"\t+|\s{2,}", line.strip())
                headers = [h.strip() for h in headers if h.strip()]
                consumed = idx + 1
                break
            consumed = idx + 1
            if lower.startswith("terms"):
                break

        if not headers:
            return rows, consumed

        col_keys = [
            "si_no",
            "testing_company_name",
            "certificate_no",
            "test_date",
            "next_test_due_date",
            "cylinder_specification",
            "cylinder_make",
            "manufacturing_date",
            "test_result",
        ]

        for line in lines[consumed:]:
            if not line.strip():
                continue
            lower = line.lower()
            if lower.startswith("terms") or "powered by" in lower:
                break
            if any(h in lower for h in _CNG_HEADERS):
                continue
            if not re.match(r"^\d", line):
                continue

            cells = re.split(r"\t+|\s{2,}", line.strip())
            if len(cells) < 3:
                cells = line.split("\t")
            if len(cells) < 3:
                continue

            row: dict[str, str] = {}
            for j, cell in enumerate(cells):
                key = col_keys[j] if j < len(col_keys) else f"col_{j}"
                row[key] = cell.strip()
            rows.append(row)
            consumed += 1

        return rows, consumed

    # ------------------------------------------------------------------
    # Supplementary JS extraction
    # ------------------------------------------------------------------

    def _extract_cng_table_js(self, page: Page) -> dict[str, str]:
        try:
            rows = page.evaluate(
                """() => {
                    const tables = document.querySelectorAll('table');
                    for (const table of tables) {
                        const header = (table.innerText || '').toLowerCase();
                        if (!header.includes('testing company') &&
                            !header.includes('cylinder')) continue;
                        const result = [];
                        const trs = table.querySelectorAll('tr');
                        let keys = [];
                        for (const tr of trs) {
                            const cells = Array.from(tr.querySelectorAll('td, th'))
                                .map(c => c.innerText.trim()).filter(Boolean);
                            if (!cells.length) continue;
                            if (cells[0].toLowerCase().includes('si.no') ||
                                cells[0].toLowerCase().includes('testing')) {
                                keys = cells.map(k => k.toLowerCase().replace(/\\s+/g, '_'));
                                continue;
                            }
                            if (!/^\\d/.test(cells[0])) continue;
                            const row = {};
                            cells.forEach((c, i) => { row[keys[i] || 'col_'+i] = c; });
                            result.push(row);
                        }
                        if (result.length) return result;
                    }
                    return [];
                }"""
            )
            if rows:
                return {
                    "CNG Hydro Testing Certificates": json.dumps(
                        rows, ensure_ascii=False
                    )
                }
        except Exception:
            pass
        return {}

    def _extract_via_javascript(self, page: Page) -> dict[str, str]:
        """Quick JS pass on any result panels (legacy / fallback)."""
        try:
            result: dict[str, str] = page.evaluate(
                """() => {
                    const data = {};
                    const ids = ['rcDetailsPanel', 'resultPanel'];
                    function add(k, v) {
                        k = (k||'').replace(/:$/, '').trim();
                        v = (v||'').trim();
                        if (k && v && k !== v) data[k] = v;
                    }
                    for (const id of ids) {
                        const el = document.getElementById(id);
                        if (!el) continue;
                        el.querySelectorAll('tr').forEach(tr => {
                            const c = Array.from(tr.querySelectorAll('td,th'))
                                .map(x => x.innerText.trim()).filter(Boolean);
                            if (c.length >= 2) { add(c[0], c[1]); }
                        });
                    }
                    return data;
                }"""
            )
            return {str(k): str(v) for k, v in (result or {}).items()}
        except Exception:
            return {}

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _resolve_column(self, label: str) -> str | None:
        normalised = normalise_label(label)
        if normalised in FIELD_MAPPING:
            return FIELD_MAPPING[normalised]

        best_key = ""
        best_col = None
        for map_key, map_col in FIELD_MAPPING.items():
            if map_key in normalised or normalised in map_key:
                if len(map_key) > len(best_key):
                    best_key = map_key
                    best_col = map_col
        return best_col

    def _merge(self, target: dict[str, str], source: dict[str, str]) -> None:
        for key, value in source.items():
            cleaned = self._clean_value(value)
            if not cleaned or cleaned == "N/A":
                continue
            existing = target.get(key)
            if existing is None or len(cleaned) > len(existing):
                target[key] = cleaned

    def _is_noise_label(self, label: str) -> bool:
        return normalise_label(label.rstrip(":")) in EXTRACTION_NOISE_LABELS

    @staticmethod
    def _split_colon_pair(text: str) -> tuple[str, str]:
        parts = text.split(":", 1)
        if len(parts) != 2:
            return "", ""
        return parts[0].strip(), parts[1].strip()

    @staticmethod
    def _clean_value(value: str) -> str:
        cleaned = re.sub(r"\s+", " ", value).strip()
        return cleaned if cleaned else "N/A"
