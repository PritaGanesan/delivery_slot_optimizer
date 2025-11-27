from ortools.constraint_solver import pywrapcp, routing_enums_pb2
import math

def _sanitize_time_windows(time_windows):
    """Return a validated list of (start, end) tuples in seconds."""
    sanitized = []
    for idx, (start, end) in enumerate(time_windows):
        # Handle None/NaN
        if start is None or end is None or (isinstance(start, float) and math.isnan(start)) or (isinstance(end, float) and math.isnan(end)):
            start, end = 0, 24 * 3600  # fallback: full day
        else:
            # Coerce to int safely
            try:
                start = int(start)
                end = int(end)
            except Exception:
                start, end = 0, 24 * 3600

        # Fix negatives and inverted ranges
        if start < 0:
            start = 0
        if end <= start:
            end = start + 3600  # ensure at least 1-hour window

        # Cap horizon to 7 days
        if end > 7 * 24 * 3600:
            end = 7 * 24 * 3600

        sanitized.append((start, end))
    return sanitized

def solve_vrptw(time_matrix, service_secs, time_windows, demands, vehicle_caps, depot_index=0, time_limit_s=20):
    # Basic config prints
    print("=== VRPTW solve config ===")
    print(f"Nodes: {len(time_matrix)} | Vehicles: {len(vehicle_caps)} | Depot index: {depot_index}")
    print(f"Time limit (s): {time_limit_s}")
    print(f"Capacity vector: {vehicle_caps}")
    print(f"Demands length: {len(demands)} | Service secs length: {len(service_secs)}")
    print("First 5 time windows (raw):", time_windows[:5] if len(time_windows) >= 5 else time_windows)

    # Sanitize time windows
    tw_clean = _sanitize_time_windows(time_windows)
    print("First 5 time windows (sanitized):", tw_clean[:5] if len(tw_clean) >= 5 else tw_clean)

    # Manager and model
    manager = pywrapcp.RoutingIndexManager(len(time_matrix), len(vehicle_caps), depot_index)
    routing = pywrapcp.RoutingModel(manager)

    # Transit callback: travel time + service time at origin node
    def transit(i, j):
        ni = manager.IndexToNode(i)
        nj = manager.IndexToNode(j)
        travel = time_matrix[ni][nj]
        svc = int(service_secs[ni]) if ni < len(service_secs) and service_secs[ni] else 0
        return int(travel) + int(svc)

    transit_cb = routing.RegisterTransitCallback(transit)
    routing.SetArcCostEvaluatorOfAllVehicles(transit_cb)

    # Time dimension: generous slack (1h) and horizon (7 days)
    routing.AddDimension(transit_cb, 60 * 60, 7 * 24 * 3600, False, "Time")
    time_dim = routing.GetDimensionOrDie("Time")

    # Apply sanitized time windows to each node
    for node in range(len(time_matrix)):
        idx = manager.NodeToIndex(node)
        start, end = tw_clean[node]
        print(f"Node {node}: applying time window {start}–{end}")
        time_dim.CumulVar(idx).SetRange(start, end)

    # Capacity dimension
    demand_cb = routing.RegisterUnaryTransitCallback(lambda i: demands[manager.IndexToNode(i)])
    routing.AddDimensionWithVehicleCapacity(demand_cb, 0, vehicle_caps, True, "Capacity")

    # Search parameters
    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    params.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    params.time_limit.seconds = int(time_limit_s)

    print("Starting solver...")
    sol = routing.SolveWithParameters(params)
    if not sol:
        print("Solver returned no solution (infeasible or time limit).")
    else:
        print("Solver found a solution.")

    return routing, manager, time_dim, sol

def extract_routes(routing, manager, time_dim, sol):
    routes = []
    if not sol:
        return routes

    for v in range(routing.vehicles()):
        idx = routing.Start(v)
        seq = []
        while not routing.IsEnd(idx):
            node = manager.IndexToNode(idx)
            arr = sol.Value(time_dim.CumulVar(idx))
            seq.append((v, node, arr))
            idx = sol.Value(routing.NextVar(idx))
        routes.append(seq)
    return routes
