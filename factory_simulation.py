import csv
from pathlib import Path

import simpy

from factorysimpy.nodes.machine import Machine
from factorysimpy.edges.buffer import Buffer
from factorysimpy.nodes.source import Source
from factorysimpy.nodes.sink import Sink

from segment_logic import NUMBER_OF_SEGMENTS, expected_connections


DEVICE_READINGS_FILE = Path(__file__).resolve().with_name(
    "device_readings.csv"
)

FAILED_SEGMENT_LINKS =  set()
#simulate fails

def monitor_connection(
    env,
    readings,
    source_segment,
    target_segment,
    disabled=False,
):
    while True:
        yield env.timeout(1)

        if not disabled:
            readings[(source_segment, target_segment)] = env.now


def write_device_readings(readings):

    with DEVICE_READINGS_FILE.open(
        "w",
        newline="",
        encoding="utf-8"
    ) as file:

        writer = csv.writer(file)

        writer.writerow([
            "positive",
            "source_segment",
            "target_segment",
            "simulation_time",
        ])

        for source, target in sorted(expected_connections()):

            positive = int((source, target) in readings)

            writer.writerow([
                positive,
                source,
                target,
                readings.get((source, target), ""),
            ])


def run_factory_simulation(simulation_time=100):

    env = simpy.Environment()

    readings = {}

    source = Source(
        env,
        id="READING_SOURCE",
        flow_item_type="item",
        inter_arrival_time=0.8,
        blocking=False,
        out_edge_selection="RANDOM",
    )

    sink = Sink(
        env,
        id="RESULT_SINK"
    )

    segments = []

    for number in range(1, NUMBER_OF_SEGMENTS + 1):

        machine = Machine(
            env,
            id=f"SEGMENT_{number:02d}",
            work_capacity=1,
            processing_delay=1.1,
            blocking=False,
            in_edge_selection="RANDOM",
            out_edge_selection="RANDOM",
        )

        segments.append(machine)

    input_buffer = Buffer(
        env,
        id="INPUT_BUFFER",
        capacity=4,
        delay=0.5,
        mode="FIFO",
    )

    input_buffer.connect(source, segments[0])



    for index in range(NUMBER_OF_SEGMENTS - 1):

        source_segment = index + 1
        target_segment = index + 2

        link = Buffer(
            env,
            id=f"LINK_{source_segment:02d}_{target_segment:02d}",
            capacity=4,
            delay=0.5,
            mode="FIFO",
        )

        link.connect(
            segments[index],
            segments[index + 1]
        )
    for segment in range(1, NUMBER_OF_SEGMENTS):

        connections = [
            (segment, segment + 1),
            (segment + 1, segment),
        ]

        for source_segment, target_segment in connections:
            env.process(
                monitor_connection(
                    env,
                    readings,
                    source_segment,
                    target_segment,
                    disabled=(source_segment, target_segment)
                             in FAILED_SEGMENT_LINKS,
                )
            )

    output_buffer = Buffer(
        env,
        id="OUTPUT_BUFFER",
        capacity=4,
        delay=0.5,
        mode="FIFO",
    )

    output_buffer.connect(segments[-1], sink)

    env.run(until=simulation_time)

    write_device_readings(readings)

    missing = set(expected_connections()) - set(readings)

    print("\nFACTORYSIMPY SIMULATION")
    print(f"Simulation stopped at time {env.now}.")
    print(f"Successful directed readings: {len(readings)}")
    print(f"Missing directed readings: {len(missing)}")

    print("\nGenerated device_readings.csv")

    return readings


if __name__ == "__main__":
    run_factory_simulation()
