from datetime import datetime, timezone
import uuid


NUMBER_OF_SEGMENTS = 31

PROCESSING_TIME_INCREASE = 0.50
THROUGHPUT_DROP = 0.30
DISCARD_RATE_INCREASE = 0.10
BLOCKED_TIME_INCREASE = 0.25
BUFFER_HIGH_OCCUPANCY = 0.80
BUFFER_OCCUPANCY_INCREASE = 0.25


def expected_connections():
    connections = set()

    for segment in range(1, NUMBER_OF_SEGMENTS + 1):
        if segment > 1:
            connections.add((segment, segment - 1))

        if segment < NUMBER_OF_SEGMENTS:
            connections.add((segment, segment + 1))

    return connections


def evaluate_segments(observed_connections):
    expected = expected_connections()
    observed = set(observed_connections)

    for source, target in observed:
        if not (1 <= source <= NUMBER_OF_SEGMENTS):
            raise ValueError(f"Invalid source segment: {source}")
        if not (1 <= target <= NUMBER_OF_SEGMENTS):
            raise ValueError(f"Invalid target segment: {target}")

    results = {}

    for segment in range(1, NUMBER_OF_SEGMENTS + 1):
        required = {
            connection
            for connection in expected
            if connection[0] == segment
        }

        missing = required - observed

        results[segment] = {
            "status": 1 if not missing else 0,
            "expected_neighbors": sorted(
                target for source, target in required
            ),
            "missing_connections": sorted(missing),
        }

    return results


def _number(row, field):
    value = row.get(field, "")

    if value in (None, ""):
        return None

    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _confidence(exceedance_ratio):
    score = 0.70 + 0.15 * max(0.0, exceedance_ratio - 1.0)
    return round(min(score, 0.99), 2)


def _make_alert(
    incident_class,
    row,
    metric,
    baseline,
    observed,
    threshold,
    unit,
    exceedance_ratio,
):
    return {
        "incident_id": uuid.uuid4().hex,
        "timestamp": datetime.now(timezone.utc).isoformat(
            timespec="seconds"
        ),
        "incident_class": incident_class,
        "confidence": _confidence(exceedance_ratio),
        "affected_subsystem": row.get("component_id", "UNKNOWN"),
        "observed_deviation": {
            "metric": metric,
            "baseline": round(baseline, 4),
            "observed": round(observed, 4),
            "threshold": round(threshold, 4),
            "unit": unit,
        },
        "evidence": {
            "component_type": row.get("component_type", ""),
            "component_id": row.get("component_id", ""),
            "segment": row.get("segment", ""),
            "simulation_time": _number(row, "simulation_time"),
            "items_processed": _number(row, "items_processed"),
            "items_discarded": _number(row, "items_discarded"),
            "discard_rate": _number(row, "discard_rate"),
            "average_buffer_occupancy": _number(
                row, "average_buffer_occupancy"
            ),
            "buffer_capacity": _number(row, "buffer_capacity"),
        },
    }


def evaluate_process_readings(current_readings, baseline_readings):
    baseline_by_component = {
        (row.get("component_type"), row.get("component_id")): row
        for row in baseline_readings
    }

    alerts = []

    for row in current_readings:
        component_type = row.get("component_type")
        component_id = row.get("component_id")

        baseline = baseline_by_component.get(
            (component_type, component_id)
        )

        if baseline is None:
            continue

        if component_type == "machine":

            base_processing = _number(
                baseline, "average_processing_time"
            )
            current_processing = _number(
                row, "average_processing_time"
            )

            if (
                base_processing is not None
                and base_processing > 0
                and current_processing is not None
            ):
                threshold = base_processing * (
                    1 + PROCESSING_TIME_INCREASE
                )

                if current_processing > threshold:
                    alerts.append(_make_alert(
                        "PROCESSING_TIME_DEVIATION",
                        row,
                        "average_processing_time",
                        base_processing,
                        current_processing,
                        threshold,
                        "simulation time units",
                        current_processing / threshold,
                    ))

            base_throughput = _number(baseline, "throughput")
            current_throughput = _number(row, "throughput")

            if (
                base_throughput is not None
                and base_throughput > 0
                and current_throughput is not None
            ):
                threshold = base_throughput * (
                    1 - THROUGHPUT_DROP
                )

                if current_throughput < threshold:
                    ratio = threshold / max(
                        current_throughput, 0.000001
                    )

                    alerts.append(_make_alert(
                        "THROUGHPUT_DROP",
                        row,
                        "throughput",
                        base_throughput,
                        current_throughput,
                        threshold,
                        "items per simulation time unit",
                        ratio,
                    ))

            base_discard = _number(baseline, "discard_rate")
            current_discard = _number(row, "discard_rate")

            if (
                base_discard is not None
                and current_discard is not None
            ):
                threshold = min(
                    1.0,
                    base_discard + DISCARD_RATE_INCREASE
                )

                if current_discard > threshold:
                    ratio = current_discard / max(
                        threshold, 0.000001
                    )

                    alerts.append(_make_alert(
                        "EXCESSIVE_ITEM_DISCARD",
                        row,
                        "discard_rate",
                        base_discard,
                        current_discard,
                        threshold,
                        "ratio",
                        ratio,
                    ))

            base_blocked = _number(
                baseline, "blocked_time_ratio"
            )
            current_blocked = _number(
                row, "blocked_time_ratio"
            )

            if (
                base_blocked is not None
                and current_blocked is not None
            ):
                threshold = min(
                    1.0,
                    base_blocked + BLOCKED_TIME_INCREASE
                )

                if current_blocked > threshold:
                    ratio = current_blocked / max(
                        threshold, 0.000001
                    )

                    alerts.append(_make_alert(
                        "EXCESSIVE_MACHINE_BLOCKING",
                        row,
                        "blocked_time_ratio",
                        base_blocked,
                        current_blocked,
                        threshold,
                        "ratio of simulation time",
                        ratio,
                    ))

        elif component_type == "buffer":

            base_occupancy = _number(
                baseline, "average_buffer_occupancy"
            )
            current_occupancy = _number(
                row, "average_buffer_occupancy"
            )
            capacity = _number(row, "buffer_capacity")

            if (
                base_occupancy is not None
                and current_occupancy is not None
                and capacity is not None
                and capacity > 0
            ):
                threshold = max(
                    capacity * BUFFER_HIGH_OCCUPANCY,
                    base_occupancy + capacity * BUFFER_OCCUPANCY_INCREASE,
                )

                if current_occupancy > threshold:
                    ratio = current_occupancy / threshold

                    alerts.append(_make_alert(
                        "BUFFER_CONGESTION",
                        row,
                        "average_buffer_occupancy",
                        base_occupancy,
                        current_occupancy,
                        threshold,
                        "items in buffer",
                        ratio,
                    ))

    return alerts
