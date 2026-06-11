#!/usr/bin/env python3
"""
VAHAN Vehicle Scraper — CLI entry point.

Usage:
    python app.py run        # Start / resume scraping
    python app.py validate   # Validate input Excel file
    python app.py stats      # Show processing statistics
"""

from __future__ import annotations

import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

# Ensure project root is on sys.path when invoked as `python app.py`
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

if sys.version_info < (3, 12):
    print(
        f"Warning: Python 3.12+ is recommended (found {sys.version.split()[0]}). "
        "Install Python 3.12 and recreate the virtual environment for best compatibility."
    )

from config import get_settings  # noqa: E402
from src.checkpoint import CheckpointManager  # noqa: E402
from src.excel_handler import ExcelHandler  # noqa: E402
from src.logger import setup_logger  # noqa: E402
from src.parser import VahanResultParser  # noqa: E402
from src.scraper import ScrapeOrchestrator, VahanScraper  # noqa: E402

app = typer.Typer(
    name="vehicle-scraper",
    help="Bulk vehicle verification via VAHAN portal browser automation.",
    add_completion=False,
)
console = Console()


def _build_components():
    """Wire up dependencies (dependency injection root)."""
    settings = get_settings()
    setup_logger(settings.log_file)

    excel_handler = ExcelHandler(
        input_file=settings.input_file,
        output_file=settings.output_file,
        vehicle_no_min_length=settings.vehicle_no_min_length,
        vehicle_no_max_length=settings.vehicle_no_max_length,
    )
    checkpoint_manager = CheckpointManager(settings.checkpoint_file)
    parser = VahanResultParser(settings.selectors)
    scraper = VahanScraper(
        settings=settings,
        parser=parser,
        excel_handler=excel_handler,
    )
    orchestrator = ScrapeOrchestrator(
        scraper=scraper,
        excel_handler=excel_handler,
        checkpoint_manager=checkpoint_manager,
        settings=settings,
    )
    return settings, excel_handler, checkpoint_manager, orchestrator


@app.command()
def run(
    no_resume: bool = typer.Option(
        False,
        "--no-resume",
        help="Ignore checkpoint and start from the first vehicle.",
    ),
    reset_checkpoint: bool = typer.Option(
        False,
        "--reset-checkpoint",
        help="Delete checkpoint file before starting.",
    ),
) -> None:
    """Read vehicle numbers from Excel and scrape VAHAN portal."""
    settings, excel_handler, checkpoint_manager, orchestrator = _build_components()

    console.print("[bold green]VAHAN Vehicle Scraper[/bold green]")
    console.print(f"Input:  {settings.input_file}")
    console.print(f"Output: {settings.output_file}")

    # Validate input before launching browser
    validation = excel_handler.validate_input()
    if validation.valid_rows == 0:
        console.print("[bold red]No valid vehicles in input file. Run `validate` for details.[/bold red]")
        raise typer.Exit(code=1)

    if validation.invalid_rows:
        console.print(
            f"[yellow]Warning: {len(validation.invalid_rows)} row(s) have validation issues "
            f"but {validation.valid_rows} valid row(s) will be processed.[/yellow]"
        )

    if reset_checkpoint:
        checkpoint_manager.reset()

    start_row = 0
    if not no_resume and checkpoint_manager.exists():
        if checkpoint_manager.ask_resume():
            data = checkpoint_manager.load()
            start_row = data.last_processed_row + 1
            console.print(f"[cyan]Resuming from row {start_row + 1}[/cyan]")
        else:
            console.print("[cyan]Starting from the beginning (checkpoint ignored).[/cyan]")

    try:
        orchestrator.run(start_row=start_row)
        console.print("[bold green]Scraping completed successfully.[/bold green]")
    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted by user. Progress saved in checkpoint.[/yellow]")
        raise typer.Exit(code=130)
    except Exception as exc:
        console.print(f"[bold red]Fatal error: {exc}[/bold red]")
        raise typer.Exit(code=1)


@app.command()
def validate() -> None:
    """Check the input Excel file format and vehicle number validity."""
    settings, excel_handler, _, _ = _build_components()

    console.print(f"[bold]Validating:[/bold] {settings.input_file}\n")
    report = excel_handler.validate_input()

    table = Table(title="Validation Summary")
    table.add_column("Metric", style="cyan")
    table.add_column("Value", style="green")
    table.add_row("Valid", "Yes" if report.is_valid else "No")
    table.add_row("Total rows", str(report.total_rows))
    table.add_row("Valid vehicles", str(report.valid_rows))
    table.add_row("Invalid rows", str(len(report.invalid_rows)))
    table.add_row("Duplicates", str(len(report.duplicate_rows)))
    console.print(table)

    for msg in report.messages:
        console.print(f"  • {msg}")

    if report.invalid_rows:
        console.print("\n[bold yellow]Invalid rows:[/bold yellow]")
        for item in report.invalid_rows[:20]:
            console.print(f"  Row {item.get('row')}: {item}")
        if len(report.invalid_rows) > 20:
            console.print(f"  ... and {len(report.invalid_rows) - 20} more")

    if report.duplicate_rows:
        console.print("\n[bold yellow]Duplicates:[/bold yellow]")
        for dup in report.duplicate_rows[:10]:
            console.print(f"  {dup}")

    raise typer.Exit(code=0 if report.valid_rows > 0 else 1)


@app.command()
def stats() -> None:
    """Show scraping progress and output statistics."""
    settings, excel_handler, checkpoint_manager, _ = _build_components()

    checkpoint = checkpoint_manager.load() if checkpoint_manager.exists() else None
    checkpoint_row = checkpoint.last_processed_row if checkpoint else None

    report = excel_handler.get_stats(checkpoint_row=checkpoint_row)

    table = Table(title="Scraper Statistics")
    table.add_column("Metric", style="cyan")
    table.add_column("Value", style="green")
    table.add_row("Input file", str(settings.input_file))
    table.add_row("Output file", str(settings.output_file))
    table.add_row("Vehicles in input", str(report.total_in_input))
    table.add_row("Rows in output", str(report.total_in_output))
    table.add_row("Successful", str(report.success_count))
    table.add_row("Failed", str(report.failed_count))
    table.add_row("Pending", str(report.pending_count))

    if checkpoint:
        table.add_row("Last checkpoint row", str(checkpoint.last_processed_row + 1))
        table.add_row("Last vehicle", checkpoint.last_vehicle_no or "N/A")
        table.add_row("Total processed", str(checkpoint.total_processed))
        table.add_row("Checkpoint updated", checkpoint.updated_at)

    console.print(table)


if __name__ == "__main__":
    app()
