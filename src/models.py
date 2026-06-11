"""
Pydantic data models for vehicle scraping pipeline.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ScrapeStatus(str, Enum):
    """Outcome of a single vehicle scrape attempt."""

    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


class VehicleInput(BaseModel):
    """A vehicle registration number read from the input Excel file."""

    row_index: int = Field(description="0-based row index in the input sheet (excluding header).")
    vehicle_no: str

    @field_validator("vehicle_no")
    @classmethod
    def normalise_vehicle_no(cls, value: str) -> str:
        return value.strip().upper().replace(" ", "").replace("-", "")


class VehicleOutput(BaseModel):
    """Structured output row written to output.xlsx — all portal fields captured."""

    model_config = ConfigDict(extra="allow")

    vehicle_no: str
    owner_name: str = "N/A"
    owner_father_name: str = "N/A"
    present_address: str = "N/A"
    permanent_address: str = "N/A"
    registration_date: str = "N/A"
    registration_valid_upto: str = "N/A"
    registering_authority: str = "N/A"
    rto_name: str = "N/A"
    state: str = "N/A"
    vehicle_class: str = "N/A"
    vehicle_category: str = "N/A"
    vehicle_type: str = "N/A"
    chassis_no: str = "N/A"
    engine_no: str = "N/A"
    maker_model: str = "N/A"
    manufacturer: str = "N/A"
    model: str = "N/A"
    body_type: str = "N/A"
    fuel_type: str = "N/A"
    color: str = "N/A"
    seating_capacity: str = "N/A"
    standing_capacity: str = "N/A"
    sleeper_capacity: str = "N/A"
    unladen_weight: str = "N/A"
    gross_vehicle_weight: str = "N/A"
    norms_type: str = "N/A"
    emission_norms: str = "N/A"
    financier: str = "N/A"
    insurance_company: str = "N/A"
    insurance_policy_no: str = "N/A"
    insurance_valid_upto: str = "N/A"
    fitness_valid_upto: str = "N/A"
    tax_valid_upto: str = "N/A"
    pollution_valid_upto: str = "N/A"
    pucc_no: str = "N/A"
    permit_no: str = "N/A"
    permit_type: str = "N/A"
    permit_valid_upto: str = "N/A"
    national_permit_no: str = "N/A"
    national_permit_valid_upto: str = "N/A"
    rc_status: str = "N/A"
    vehicle_status: str = "N/A"
    cng_certificates: str = "N/A"
    status: ScrapeStatus = ScrapeStatus.FAILED
    error_message: str = "N/A"
    scraped_at: str = Field(default_factory=lambda: _utc_now_iso())
    raw_data: str = "{}"

    @classmethod
    def from_failure(
        cls,
        vehicle_no: str,
        error_message: str,
        raw_data: dict[str, str] | None = None,
    ) -> VehicleOutput:
        import json

        return cls(
            vehicle_no=vehicle_no,
            status=ScrapeStatus.FAILED,
            error_message=error_message,
            raw_data=json.dumps(raw_data or {}, ensure_ascii=False, indent=2),
        )

    @classmethod
    def from_success(
        cls,
        vehicle_no: str,
        mapped_fields: dict[str, str],
        raw_data: dict[str, str],
    ) -> VehicleOutput:
        import json

        data: dict[str, Any] = {
            "vehicle_no": vehicle_no,
            "status": ScrapeStatus.SUCCESS,
            "error_message": "N/A",
            "raw_data": json.dumps(raw_data, ensure_ascii=False, indent=2),
        }
        # Apply every mapped portal field to its Excel column
        for column, value in mapped_fields.items():
            if column in data and column == "vehicle_no":
                continue
            data[column] = value

        return cls(**data)

    def to_row_dict(self) -> dict[str, str]:
        """Convert to a flat dict matching OUTPUT_COLUMNS."""
        row = {col: "N/A" for col in _output_keys()}
        dumped = self.model_dump()
        for key, value in dumped.items():
            if key not in row:
                continue
            if key == "status" and isinstance(value, ScrapeStatus):
                row[key] = value.value
            else:
                row[key] = str(value) if value is not None and str(value).strip() else "N/A"
        return row


class CheckpointData(BaseModel):
    """Persisted resume state."""

    last_processed_row: int = Field(
        default=-1,
        description="Last successfully processed 0-based input row index.",
    )
    last_vehicle_no: str | None = None
    updated_at: str = Field(default_factory=lambda: _utc_now_iso())
    total_processed: int = 0
    total_success: int = 0
    total_failed: int = 0


class ValidationReport(BaseModel):
    """Result of validating the input Excel file."""

    is_valid: bool
    total_rows: int = 0
    valid_rows: int = 0
    invalid_rows: list[dict[str, Any]] = Field(default_factory=list)
    duplicate_rows: list[str] = Field(default_factory=list)
    messages: list[str] = Field(default_factory=list)


class StatsReport(BaseModel):
    """Aggregated statistics from output and checkpoint files."""

    total_in_input: int = 0
    total_in_output: int = 0
    success_count: int = 0
    failed_count: int = 0
    pending_count: int = 0
    last_checkpoint_row: int | None = None
    last_vehicle_no: str | None = None


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _output_keys() -> list[str]:
    from config import OUTPUT_COLUMNS

    return OUTPUT_COLUMNS
