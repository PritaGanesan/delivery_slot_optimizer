import streamlit as st
import pandas as pd
from time_utils import parse_iso_to_epoch, epoch_to_iso, assign_slot
from distance_matrix import build_time_matrix
from vrptw import solve_vrptw, extract_routes

st.title("Delivery Slot Optimizer")

orders_file = st.file_uploader("Upload orders.csv", type=["csv"])
vehicles_file = st.file_uploader("Upload vehicles.csv", type=["csv"])

slot_minutes = st.selectbox("Slot size (minutes)", [60, 90, 120], index=2)
avg_speed = st.slider("Avg speed (km/h)", 20, 50, 25)
time_limit = st.slider("Solver time limit (seconds)", 10, 60, 20)

def to_iso_with_seconds(s: str) -> str:
    """Normalize timestamps to ISO 8601 with seconds: YYYY-MM-DDTHH:MM:SS."""
    s = str(s).strip()
    if "T" not in s:
        s = s.replace(" ", "T")
    # add seconds if missing
    if len(s) == 16:  # YYYY-MM-DDTHH:MM
        s = s + ":00"
    return s

def check_time_window_sanity(tw, horizon_sec):
    """Return list of (node_index, start, end, issue) for problematic windows."""
    issues = []
    for i, (s, e) in enumerate(tw):
        try:
            s = int(s)
            e = int(e)
        except Exception:
            issues.append((i, s, e, "non-integer values"))
            continue
        if s < 0:
            issues.append((i, s, e, "negative start"))
        if e <= s:
            issues.append((i, s, e, "end <= start"))
        if (e - s) < 3600:
            issues.append((i, s, e, "too narrow (<1h)"))
        if e > horizon_sec:
            issues.append((i, s, e, "exceeds horizon"))
    return issues

if st.button("Run optimizer") and orders_file and vehicles_file:
    # Load CSVs
    orders = pd.read_csv(orders_file)
    vehicles = pd.read_csv(vehicles_file)

    # Normalize timestamp strings to ISO 8601 with seconds
    orders["earliest_iso"] = orders["earliest_iso"].apply(to_iso_with_seconds)
    orders["latest_iso"] = orders["latest_iso"].apply(to_iso_with_seconds)
    vehicles["start_time_iso"] = vehicles["start_time_iso"].apply(to_iso_with_seconds)
    vehicles["end_time_iso"] = vehicles["end_time_iso"].apply(to_iso_with_seconds)

    # Build point list: depot first, then orders
    depot_lat = float(vehicles.iloc[0]["start_lat"])
    depot_lng = float(vehicles.iloc[0]["start_lng"])
    depot = (depot_lat, depot_lng)
    points = [depot] + list(zip(orders["lat"].astype(float), orders["lng"].astype(float)))

    # Distance/time matrix (must be square with depot included)
    tm = build_time_matrix(points, avg_speed_kmph=avg_speed)

    # Service times (seconds), node 0 (depot) has 0 service
    service = [0] + (orders["service_min"].fillna(8).astype(int) * 60).tolist()

    # Demands, node 0 (depot) has 0 demand
    demands = [0] + orders["demand_units"].fillna(0).astype(int).tolist()

    # Vehicle capacities
    caps = vehicles["capacity_units"].fillna(0).astype(int).tolist()

    # Depot start/end as epoch seconds (absolute)
    depot_start_abs = parse_iso_to_epoch(vehicles.iloc[0]["start_time_iso"])
    depot_end_abs = parse_iso_to_epoch(vehicles.iloc[0]["end_time_iso"])

    # Build relative time windows (offset from depot start = base = 0)
    base = depot_start_abs
    depot_tw = (0, max(3600, depot_end_abs - base))  # ensure at least 1 hour

    order_earliest_abs = orders["earliest_iso"].apply(parse_iso_to_epoch)
    order_latest_abs = orders["latest_iso"].apply(parse_iso_to_epoch)

    order_earliest_rel = order_earliest_abs.apply(lambda t: max(0, int(t - base)))
    order_latest_rel = order_latest_abs.apply(lambda t: max(0, int(t - base)))

    # Fix any inverted or zero-length windows with a minimum width of 1 hour
    def fix_window(s, e):
        s = max(0, int(s))
        e = max(0, int(e))
        if e <= s:
            e = s + 3600
        return (s, e)

    tw_orders = [fix_window(s, e) for s, e in zip(order_earliest_rel.tolist(), order_latest_rel.tolist())]
    tw = [depot_tw] + tw_orders

    # Basic alignment checks
    nodes = len(points)
    tm_rows = len(tm)
    tm_cols = len(tm[0]) if tm_rows > 0 else 0
    aligned = (nodes == tm_rows == tm_cols == len(service) == len(demands) == len(tw))

    st.write({
        "nodes": nodes,
        "tm_rows": tm_rows,
        "tm_cols": tm_cols,
        "windows": len(tw),
        "service_len": len(service),
        "demands_len": len(demands),
        "vehicles": len(caps),
        "aligned": aligned,
    })
    st.write("Sample windows (relative):", tw[:5])
    st.write("Depot window (relative):", depot_tw)

    if not aligned:
        st.error("Input arrays are misaligned. Ensure depot is included in points/time matrix and lengths match.")
        st.stop()

    # Time window sanity check (use same horizon as vrptw.py: 7 days)
    horizon_sec = 7 * 24 * 3600
    bad_windows = check_time_window_sanity(tw, horizon_sec)
    if bad_windows:
        st.warning("Found problematic time windows (showing up to 20):")
        st.write(bad_windows[:20])
        st.error("Fix the above time windows (CSV or parsing) and re-run.")
        st.stop()
    else:
        st.success("All time windows look sane ✅")

    # Solve VRPTW
    routing, manager, time_dim, sol = solve_vrptw(
        tm, service, tw, demands, caps, depot_index=0, time_limit_s=time_limit
    )

    if not sol:
        st.error("No feasible solution. Try increasing vehicles, widening windows, or raising time limit.")
    else:
        routes = extract_routes(routing, manager, time_dim, sol)
        rows = []
        for vroute in routes:
            stop = 0
            for v, idx_node, arr_rel in vroute:
                # idx_node is node index in manager; node 0 = depot
                if idx_node == 0:
                    # Skip depot in output table
                    continue
                stop += 1
                order = orders.iloc[idx_node - 1]

                # Convert relative arrival to absolute epoch for display and window check
                arr_abs = base + int(arr_rel)
                earliest_abs = parse_iso_to_epoch(order["earliest_iso"])
                latest_abs = parse_iso_to_epoch(order["latest_iso"])

                rows.append({
                    "vehicle_id": f"{vehicles.iloc[v]['vehicle_id']}",
                    "stop_order": stop,
                    "order_id": order["order_id"],
                    "ETA": epoch_to_iso(arr_abs),
                    "slot": assign_slot(arr_abs, slot_minutes),
                    "within_window": (earliest_abs <= arr_abs <= latest_abs),
                })

        df = pd.DataFrame(rows).sort_values(["vehicle_id", "stop_order"])
        st.subheader("Routes")
        st.dataframe(df, use_container_width=True)

        st.subheader("KPIs")
        on_time_rate = float(df["within_window"].mean()) if len(df) > 0 else 0.0
        st.write({
            "total_stops": int(len(df)),
            "vehicles_used": int(df["vehicle_id"].nunique()),
            "on_time_rate": round(on_time_rate, 3),
        })

        st.download_button("Download schedules CSV", df.to_csv(index=False), "schedules.csv", "text/csv")
