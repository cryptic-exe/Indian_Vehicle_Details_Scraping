"""
Excel input / output handling using Pandas and OpenPyXL.
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
from loguru import logger

from config import INPUT_COLUMN, OUTPUT_COLUMNS
from src.models import ScrapeStatus, StatsReport, ValidationReport, VehicleInput, VehicleOutput


class ExcelHandler:
    """Read vehicle numbers from input and persist scrape results."""

    def __init__(
        self,
        input_file: Path,
        output_file: Path,
        vehicle_no_min_length: int = 6,
        vehicle_no_max_length: int = 12,
    ) -> None:
        self._input_file = input_file
        self._output_file = output_file
        self._min_len = vehicle_no_min_length
        self._max_len = vehicle_no_max_length

    @property
    def input_file(self) -> Path:
        return self._input_file

    @property
    def output_file(self) -> Path:
        return self._output_file

    def read_vehicles(self) -> list[VehicleInput]:
        """Load all vehicle numbers from the input Excel file."""
        if not self._input_file.exists():
            raise FileNotFoundError(f"Input file not found: {self._input_file}")

        df = pd.read_excel(self._input_file, engine="openpyxl")

        if INPUT_COLUMN not in df.columns:
            raise ValueError(
                f"Input file must contain a '{INPUT_COLUMN}' column. "
                f"Found columns: {list(df.columns)}"
            )

        vehicles: list[VehicleInput] = []
        for idx, row in df.iterrows():
            raw = row[INPUT_COLUMN]
            if pd.isna(raw):
                continue
            vehicles.append(
                VehicleInput(row_index=int(idx), vehicle_no=str(raw))
            )

        logger.info("Loaded {} vehicle(s) from {}", len(vehicles), self._input_file)
        return vehicles

    def validate_input(self) -> ValidationReport:
        """Validate the input Excel file structure and vehicle number formats."""
        messages: list[str] = []
        invalid_rows: list[dict] = []
        duplicate_rows: list[str] = []
        valid_count = 0

        if not self._input_file.exists():
            return ValidationReport(
                is_valid=False,
                messages=[f"Input file not found: {self._input_file}"],
            )

        try:
            df = pd.read_excel(self._input_file, engine="openpyxl")
        except Exception as exc:
            return ValidationReport(
                is_valid=False,
                messages=[f"Could not read Excel file: {exc}"],
            )

        if INPUT_COLUMN not in df.columns:
            return ValidationReport(
                is_valid=False,
                total_rows=len(df),
                messages=[
                    f"Missing required column '{INPUT_COLUMN}'. "
                    f"Available: {list(df.columns)}"
                ],
            )

        seen: set[str] = set()
        pattern = re.compile(r"^[A-Z]{2}\d{1,2}[A-Z]{1,3}\d{1,4}$")

        for idx, row in df.iterrows():
            raw = row[INPUT_COLUMN]
            if pd.isna(raw):
                invalid_rows.append({"row": int(idx) + 2, "reason": "Empty cell"})
                continue

            vehicle_no = str(raw).strip().upper().replace(" ", "").replace("-", "")

            if vehicle_no in seen:
                duplicate_rows.append(vehicle_no)
            seen.add(vehicle_no)

            reasons: list[str] = []
            if len(vehicle_no) < self._min_len:
                reasons.append(f"Too short (min {self._min_len})")
            if len(vehicle_no) > self._max_len:
                reasons.append(f"Too long (max {self._max_len})")
            if not pattern.match(vehicle_no):
                reasons.append("Does not match standard Indian format (e.g. DL1AB1234)")

            if reasons:
                invalid_rows.append(
                    {"row": int(idx) + 2, "vehicle_no": vehicle_no, "reason": "; ".join(reasons)}
                )
            else:
                valid_count += 1

        total = len(df)
        is_valid = valid_count > 0 and len(invalid_rows) == 0

        if valid_count == 0:
            messages.append("No valid vehicle numbers found.")
        else:
            messages.append(f"{valid_count} valid vehicle number(s) ready for processing.")

        if invalid_rows:
            messages.append(f"{len(invalid_rows)} row(s) have validation issues.")
        if duplicate_rows:
            messages.append(f"{len(set(duplicate_rows))} duplicate vehicle number(s) detected.")

        return ValidationReport(
            is_valid=is_valid,
            total_rows=total,
            valid_rows=valid_count,
            invalid_rows=invalid_rows,
            duplicate_rows=list(set(duplicate_rows)),
            messages=messages,
        )

    def append_result(self, result: VehicleOutput) -> None:
        """Append a single result row to the output Excel file."""
        self._output_file.parent.mkdir(parents=True, exist_ok=True)
        row_df = pd.DataFrame([result.to_row_dict()], columns=OUTPUT_COLUMNS)

        if self._output_file.exists():
            existing = pd.read_excel(self._output_file, engine="openpyxl")
            combined = pd.concat([existing, row_df], ignore_index=True)
        else:
            combined = row_df

        combined.to_excel(self._output_file, index=False, engine="openpyxl")
        logger.debug("Saved result for {} to {}", result.vehicle_no, self._output_file)

    def save_all_results(self, results: list[VehicleOutput]) -> None:
        """Overwrite output file with a full result set."""
        self._output_file.parent.mkdir(parents=True, exist_ok=True)
        rows = [r.to_row_dict() for r in results]
        df = pd.DataFrame(rows, columns=OUTPUT_COLUMNS)
        df.to_excel(self._output_file, index=False, engine="openpyxl")
        logger.info("Saved {} result(s) to {}", len(results), self._output_file)

    def load_existing_output_vehicle_nos(self) -> set[str]:
        """Return vehicle numbers already present in the output file."""
        if not self._output_file.exists():
            return set()
        try:
            df = pd.read_excel(self._output_file, engine="openpyxl")
            if "vehicle_no" not in df.columns:
                return set()
            return {str(v).strip().upper() for v in df["vehicle_no"].dropna()}
        except Exception as exc:
            logger.warning("Could not read existing output file: {}", exc)
            return set()

    def get_stats(self, checkpoint_row: int | None = None) -> StatsReport:
        """Build a statistics report from input, output, and checkpoint data."""
        report = StatsReport(last_checkpoint_row=checkpoint_row)

        try:
            vehicles = self.read_vehicles()
            report.total_in_input = len(vehicles)
        except Exception:
            pass

        if self._output_file.exists():
            try:
                df = pd.read_excel(self._output_file, engine="openpyxl")
                report.total_in_output = len(df)
                if "status" in df.columns:
                    statuses = df["status"].astype(str).str.upper()
                    report.success_count = int((statuses == ScrapeStatus.SUCCESS.value).sum())
                    report.failed_count = int((statuses == ScrapeStatus.FAILED.value).sum())
            except Exception as exc:
                logger.warning("Could not read output for stats: {}", exc)

        report.pending_count = max(0, report.total_in_input - report.total_in_output)
        return report
