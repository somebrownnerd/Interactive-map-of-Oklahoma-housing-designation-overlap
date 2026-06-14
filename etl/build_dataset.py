"""
Orchestrates the full ETL pipeline:
  download -> transform -> overlap -> data/processed/combined.parquet

Run with:  python -m etl.build_dataset
"""
from __future__ import annotations

import time


def main() -> None:
    t0 = time.time()
    print("=" * 60)
    print("Oklahoma Overlap App — Full ETL Build")
    print("=" * 60)

    print("\n-- Phase 1: Data Acquisition -----------------------------------")
    from etl.download import main as download_main
    download_main()

    print("\n-- Phase 2: Cleaning & Normalization ---------------------------")
    from etl.transform import main as transform_main
    transform_main()

    print("\n-- Phase 3: Overlap Engine -------------------------------------")
    from etl.overlap import main as overlap_main
    overlap_main()

    elapsed = time.time() - t0
    print(f"\n{'='*60}")
    print(f"Build complete in {elapsed:.1f}s")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
