import argparse
import csv
import json
from pathlib import Path
import shutil
import subprocess
import sys

from segment_logic import (
    NUMBER_OF_SEGMENTS,
    evaluate_process_readings,
    evaluate_segments,
)
from factory_simulation import run_factory_simulation


BASE_DIR = Path(__file__).resolve().parent

DATA_FILE = BASE_DIR / "device_readings.csv"
PROCESS_FILE = BASE_DIR / "process_readings.csv"
BASELINE_FILE = BASE_DIR / "process_baseline.csv"
RESULTS_FILE = BASE_DIR / "segment_results.csv"
ALERTS_FILE = BASE_DIR / "alerts.json"


def read_csv(file_path):
    if not file_path.exists():
        return []

    with file_path.open(
        newline="",
        encoding="utf-8"
    ) as file:
        return list(csv.DictReader(file))


def load_device_readings():
    connections = []

    with DATA_FILE.open(
        newline="",
        encoding="utf-8"
    ) as file:
        reader = csv.DictReader(file)

        for row in reader:
            if int(row["positive"]) == 1:
                connections.append((
                    int(row["source_segment"]),
                    int(row["target_segment"]),
                ))

    return connections


def save_segment_results(results):
    with RESULTS_FILE.open(
        "w",
        newline="",
        encoding="utf-8"
    ) as file:
        writer = csv.writer(file)

        writer.writerow([
            "segment",
            "status",
            "expected_neighbors",
            "missing_connections",
        ])

        for segment, result in results.items():
            writer.writerow([
                segment,
                result["status"],
                ";".join(map(str, result["expected_neighbors"])),
                ";".join(
                    f"{source}->{target}"
                    for source, target in result["missing_connections"]
                ),
            ])


def save_alerts(alerts):
    with ALERTS_FILE.open("w", encoding="utf-8") as file:
        json.dump(alerts, file, indent=4)


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--calibrate",
        action="store_true",
        help="Save the current known-good simulation as the process baseline.",
    )

    parser.add_argument(
        "--simulation-time",
        type=float,
        default=100,
    )

    args = parser.parse_args()

    print("31-SEGMENT FACTORY MONITOR")
    print("=" * 40)

    run_factory_simulation(simulation_time=args.simulation_time)

    connections = load_device_readings()
    process_readings = read_csv(PROCESS_FILE)

    results = evaluate_segments(connections)
    save_segment_results(results)

    passed = sum(
        result["status"] == 1 for result in results.values()
    )
    failed = NUMBER_OF_SEGMENTS - passed

    print("\nCOMMUNICATION RESULTS")

    for segment, result in results.items():
        print(
            f"Segment {segment:02}: "
            f"{'PASS' if result['status'] else 'FAIL'}"
        )

    print("\nCOMMUNICATION SUMMARY")
    print(f"Total segments: {NUMBER_OF_SEGMENTS}")
    print(f"Passing segments: {passed}")
    print(f"Failing segments: {failed}")
    print("Saved segment_results.csv")

    if args.calibrate:

        if not process_readings:
            raise RuntimeError(
                "No process readings were generated."
            )

        shutil.copyfile(PROCESS_FILE, BASELINE_FILE)

        alerts = []

        print("\nKnown-good process baseline saved.")
        print("Saved process_baseline.csv")
        print("Run without --calibrate to evaluate future simulations.")

    elif BASELINE_FILE.exists():

        baseline_readings = read_csv(BASELINE_FILE)

        alerts = evaluate_process_readings(
            process_readings,
            baseline_readings,
        )

        print(f"\nProcess anomalies detected: {len(alerts)}")

        for alert in alerts:
            print(
                f"{alert['incident_class']} | "
                f"{alert['affected_subsystem']} | "
                f"{alert['observed_deviation']}"
            )

    else:

        alerts = []

        print("\nNo process baseline found.")
        print(
            "Run main.py with --calibrate using a known-good "
            "simulation first."
        )

    save_alerts(alerts)

    print(f"Saved {len(alerts)} alerts to alerts.json")


if __name__ == "__main__":
    main()

    subprocess.run(
        [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            str(BASE_DIR / "operator_console.py"),
        ],
        cwd=BASE_DIR,
        check=True,
    )
