import csv
import json
from datetime import datetime
from pathlib import Path

import streamlit as st


BASE_DIR = Path(__file__).resolve().parent

RESULTS_FILE = BASE_DIR / "segment_results.csv"
PROCESS_FILE = BASE_DIR / "process_readings.csv"
BASELINE_FILE = BASE_DIR / "process_baseline.csv"
ALERTS_FILE = BASE_DIR / "alerts.json"
STATE_FILE = BASE_DIR / "alarm_state.json"

st.set_page_config(
    page_title="Operator Console",
    page_icon="OC",
    layout="wide"
)


def load_csv(file_path):
    if not file_path.exists():
        return []

    with file_path.open(
        newline="",
        encoding="utf-8"
    ) as file:
        return list(csv.DictReader(file))


def load_alerts():
    if not ALERTS_FILE.exists():
        return []

    with ALERTS_FILE.open(encoding="utf-8") as file:
        data = json.load(file)

    return data if isinstance(data, list) else data.get("alerts", [])


def load_alarm_state():
    if STATE_FILE.exists():
        with STATE_FILE.open(encoding="utf-8") as file:
            return json.load(file)

    return {"active": {}, "events": []}


def save_alarm_state(state):
    with STATE_FILE.open("w", encoding="utf-8") as file:
        json.dump(state, file, indent=4)


def log_event(state, event, segment, details):
    state["events"].append({
        "time": datetime.now().isoformat(timespec="seconds"),
        "event": event,
        "segment": segment,
        "details": details
    })

    state["events"] = state["events"][-500:]


def update_alarms(results, state):
    current_failures = {}

    for row in results:
        if int(row["status"]) == 0:
            segment = int(row["segment"])
            missing = row["missing_connections"]
            signature = f"{segment}:{missing}"

            current_failures[signature] = {
                "segment": segment,
                "details": missing
            }

    previous = state["active"]
    updated = {}

    for signature, fault in current_failures.items():

        if signature in previous:
            updated[signature] = previous[signature]

        else:
            updated[signature] = {
                **fault,
                "acknowledged": False
            }

            log_event(
                state,
                "ALARM RAISED",
                fault["segment"],
                fault["details"]
            )

    for signature, fault in previous.items():

        if signature not in current_failures:
            log_event(
                state,
                "ALARM CLEARED",
                fault["segment"],
                fault["details"]
            )

    state["active"] = updated
    save_alarm_state(state)


def main():
    st.title("Operator Console")

    st.caption(
        "Spine Factory Simulation | "
        "Process and Communication Monitoring"
    )

    if st.button("Reload Latest Results"):
        st.rerun()

    results = load_csv(RESULTS_FILE)
    process_readings = load_csv(PROCESS_FILE)
    alerts = load_alerts()

    if not results:
        st.warning(
            "No monitoring results found. "
            "Run main.py to generate the monitoring files."
        )
        return

    state = load_alarm_state()
    update_alarms(results, state)

    passed = sum(
        int(row["status"]) == 1 for row in results
    )
    failed = len(results) - passed

    active_alarms = state["active"]

    unacknowledged = sum(
        not alarm["acknowledged"]
        for alarm in active_alarms.values()
    )

    st.subheader("System Overview")

    col1, col2, col3, col4, col5 = st.columns(5)

    col1.metric("Total Segments", len(results))
    col2.metric("Communication PASS", passed)
    col3.metric("Communication FAIL", failed)
    col4.metric("Process Alerts", len(alerts))
    col5.metric("Unacknowledged Alarms", unacknowledged)

    st.divider()

    st.subheader("Process Anomaly Alerts")

    if not BASELINE_FILE.exists():

        st.warning(
            "No known-good baseline is available. "
            "Run main.py with --calibrate using a normal "
            "simulation first."
        )

    elif alerts:

        for alert in alerts:

            with st.container(border=True):

                st.error(
                    alert["incident_class"].replace("_", " ")
                )

                st.write(
                    f"Affected subsystem: "
                    f"{alert['affected_subsystem']}"
                )

                st.write(
                    f"Rule confidence score: "
                    f"{alert['confidence']:.2f}"
                )

                st.write("Observed deviation")
                st.json(alert["observed_deviation"])

                st.write("Supporting evidence")
                st.json(alert["evidence"])

    else:

        st.success(
            "No process anomalies detected in the latest simulation."
        )

    st.divider()

    st.subheader("Process Telemetry")

    machine_readings = [
        row for row in process_readings
        if row["component_type"] == "machine"
    ]

    buffer_readings = [
        row for row in process_readings
        if row["component_type"] == "buffer"
    ]

    system_readings = [
        row for row in process_readings
        if row["component_type"] == "system"
    ]

    if machine_readings:

        st.write("Machine Performance")

        st.dataframe(
            machine_readings,
            use_container_width=True,
            hide_index=True,
        )

    else:

        st.info("No machine telemetry is available.")

    if buffer_readings:

        st.write("Buffer Occupancy")

        st.dataframe(
            buffer_readings,
            use_container_width=True,
            hide_index=True,
        )

    if system_readings:

        st.write("Overall Production")

        st.dataframe(
            system_readings,
            use_container_width=True,
            hide_index=True,
        )

    st.divider()

    st.subheader("Communication Alarms")

    if active_alarms:

        for signature, alarm in list(active_alarms.items()):

            with st.container(border=True):

                st.error(
                    f"COMMUNICATION FAILURE - "
                    f"SEGMENT {alarm['segment']:02}"
                )

                st.write(
                    f"Missing connection: {alarm['details']}"
                )

                if alarm["acknowledged"]:

                    st.info("Acknowledged by operator.")

                else:

                    st.warning("Operator attention required.")

                    if st.button(
                        "Acknowledge Alarm",
                        key=f"ack_{signature}"
                    ):

                        state["active"][signature][
                            "acknowledged"
                        ] = True

                        log_event(
                            state,
                            "ALARM ACKNOWLEDGED",
                            alarm["segment"],
                            alarm["details"]
                        )

                        save_alarm_state(state)
                        st.rerun()

    else:

        st.success("No active communication alarms.")

    st.divider()

    st.subheader("Segment Communication Status")

    for row in results:

        segment = int(row["segment"])
        status = int(row["status"])

        if status == 1:

            st.success(
                f"Segment {segment:02} - PASS"
            )

        else:

            st.error(
                f"Segment {segment:02} - FAIL | "
                f"Missing: {row['missing_connections']}"
            )

    st.divider()

    st.subheader("Communication Event History")

    if state["events"]:

        for event in reversed(state["events"][-50:]):

            st.write(
                f"**{event['time']}** | "
                f"{event['event']} | "
                f"Segment {event['segment']:02} | "
                f"{event['details']}"
            )

    else:

        st.info("No communication events recorded.")

    st.caption(
        "Reload Latest Results refreshes the files displayed "
        "in this console. Run main.py to execute a new simulation."
    )


if __name__ == "__main__":
    main()
