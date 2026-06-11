"""
Checkpoint management for resumable scraping sessions.
"""

from __future__ import annotations

import json
from pathlib import Path

from loguru import logger

from src.models import CheckpointData


class CheckpointManager:
    """Read / write checkpoint.json for resume support."""

    def __init__(self, checkpoint_file: Path) -> None:
        self._path = checkpoint_file

    @property
    def path(self) -> Path:
        return self._path

    def exists(self) -> bool:
        return self._path.exists()

    def load(self) -> CheckpointData:
        if not self.exists():
            return CheckpointData()
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            return CheckpointData.model_validate(raw)
        except Exception as exc:
            logger.warning("Could not load checkpoint ({}); starting fresh.", exc)
            return CheckpointData()

    def save(self, data: CheckpointData) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(
            data.model_dump_json(indent=2),
            encoding="utf-8",
        )
        logger.info(
            "Checkpoint updated — row {}, vehicle {}, success={}, failed={}",
            data.last_processed_row,
            data.last_vehicle_no,
            data.total_success,
            data.total_failed,
        )

    def update_after_vehicle(
        self,
        row_index: int,
        vehicle_no: str,
        success: bool,
    ) -> CheckpointData:
        data = self.load()
        data.last_processed_row = row_index
        data.last_vehicle_no = vehicle_no
        data.total_processed += 1
        if success:
            data.total_success += 1
        else:
            data.total_failed += 1
        from src.models import _utc_now_iso

        data.updated_at = _utc_now_iso()
        self.save(data)
        return data

    def reset(self) -> None:
        if self.exists():
            self._path.unlink()
            logger.info("Checkpoint file deleted.")

    def ask_resume(self) -> bool:
        """Prompt the user whether to resume from the last checkpoint."""
        data = self.load()
        if data.last_processed_row < 0:
            return False

        print(
            f"\nCheckpoint found: last processed row {data.last_processed_row + 1} "
            f"({data.last_vehicle_no or 'unknown'})."
        )
        answer = input("Resume from last checkpoint? (y/n): ").strip().lower()
        return answer in {"y", "yes"}
