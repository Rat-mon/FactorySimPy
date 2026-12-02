import csv
from pathlib import Path

import simpy

from factorysimpy.nodes.machine import Machine
from factorysimpy.edges.buffer import Buffer
from factorysimpy.nodes.source import Source
from factorysimpy.nodes.sink import Sink

from segment_logic import NUMBER_OF_SEGMENTS, expected_connections


BASE_DIR = Path(__file__).resolve().parent
DEVICE_READINGS_FILE = BASE_DIR / "device_readings.csv"
PROCESS_READINGS_FILE = BASE_DIR / "process_readings.csv"

FAILED_SEGMENT_LINKS = set()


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


def write_process_readings(segments, buffers, sink, simulation_time):
    fieldnames = [
        "component_type",
        "component_id",
        "segment",
        "simulation_time",
        "items_processed",
        "items_discarded",
        "average_processing_time",
        "throughput",
        "discard_rate",
        "idle_state_time",
        "processing_state_time",
        "blocked_state_time",
        "blocked_time_ratio",
        "buffer_capacity",
        "average_buffer_occupancy",
        "current_buffer_occupancy",
        "sink_items_received",
        "system_average_cycle_time",
    ]

    with PROCESS_READINGS_FILE.open(
        "w",
        newline="",
        encoding="utf-8"
    ) as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()

        for number, machine in enumerate(segments, start=1):
            stats = machine.stats
            state_times = stats["total_time_spent_in_states"]
            processed = stats["num_item_processed"]
            discarded = stats["num_item_discarded"]
            total_attempts = processed + discarded

            processing_average = (
                machine.per_thread_total_time_in_processing_state
            )

            if total_attempts == 0:
                processing_average = ""

            blocked_time = state_times.get(
                "ATLEAST_ONE_BLOCKED_STATE", 0.0
            )

            writer.writerow({
                "component_type": "machine",
                "component_id": machine.id,
                "segment": number,
                "simulation_time": simulation_time,
                "items_processed": processed,
                "items_discarded": discarded,
                "average_processing_time": processing_average,
                "throughput": processed / simulation_time,
                "discard_rate": (
                    discarded / total_attempts if total_attempts else 0.0
                ),
                "idle_state_time": state_times.get("IDLE_STATE", 0.0),
                "processing_state_time": state_times.get(
                    "ATLEAST_ONE_PROCESSING_STATE", 0.0
                ),
                "blocked_state_time": blocked_time,
                "blocked_time_ratio": blocked_time / simulation_time,
            })

        for buffer in buffers:
            writer.writerow({
                "component_type": "buffer",
                "component_id": buffer.id,
                "simulation_time": simulation_time,
                "buffer_capacity": buffer.capacity,
                "average_buffer_occupancy": buffer.stats[
                    "time_averaged_num_of_items_in_buffer"
                ],
                "current_buffer_occupancy": buffer.get_occupancy(),
            })

        received = sink.stats["num_item_received"]
        total_cycle_time = sink.stats["total_cycle_time"]

        writer.writerow({
            "component_type": "system",
            "component_id": sink.id,
            "simulation_time": simulation_time,
            "sink_items_received": received,
            "system_average_cycle_time": (
                total_cycle_time / received if received else ""
            ),
        })


def run_factory_simulation(simulation_time=100):
    if simulation_time <= 0:
        raise ValueError("simulation_time must be greater than zero.")

    env = simpy.Environment()
    readings = {}
    segments = []
    buffers = []

    source = Source(
        env,
        id="READING_SOURCE",
        flow_item_type="item",
        inter_arrival_time=0.8,
        blocking=False,
        out_edge_selection="RANDOM",
    )

    sink = Sink(env, id="RESULT_SINK")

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

    buffers.append(input_buffer)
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

        buffers.append(link)
        link.connect(segments[index], segments[index + 1])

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

    buffers.append(output_buffer)
    output_buffer.connect(segments[-1], sink)

    env.run(until=simulation_time)

    for machine in segments:
        machine.update_final_state_time(env.now)

    for buffer in buffers:
        buffer.update_final_buffer_avg_content(env.now)

    write_device_readings(readings)
    write_process_readings(segments, buffers, sink, env.now)

    missing = set(expected_connections()) - set(readings)

    print("\nFACTORYSIMPY SIMULATION")
    print(f"Simulation stopped at time {env.now}.")
    print(f"Successful directed readings: {len(readings)}")
    print(f"Missing directed readings: {len(missing)}")
    print(f"Items received by sink: {sink.stats['num_item_received']}")
    print("Generated device_readings.csv")
    print("Generated process_readings.csv")

    return readings


if __name__ == "__main__":
    run_factory_simulation()
