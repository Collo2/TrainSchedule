from ortools.sat.python import cp_model
from utils import build_operation_index, load_solution_events, group_by_resource

#Function for calculating the total time for the entire operation
def total_time(ops):
    latest_start_time = 0
    total_duration = 0

    for op in ops.values():
        total_duration += op["duration"]

        if op["start_ub"] != float("inf"):
            latest_start_time = max(latest_start_time, op["start_ub"])
        else:
            latest_start_time = max(latest_start_time, op["start_lb"])

    return latest_start_time + total_duration


def cp_sat_check(problem, solution):
    ops = build_operation_index(problem)
    start_times = load_solution_events(solution)
    active_ops = set(start_times.keys())

    range = total_time(ops)

    # Declaring the model
    model = cp_model.CpModel()

    # Creating dicts for the variables
    starts = {}
    ends = {}
    intervals = {}

    # Creating a variable for each operation in the solution
    for key in active_ops:
        op = ops[key]

        # Creating starts variable
        ub = op["start_ub"]

        if ub == float("inf"):
            ub = range

        starts[key] = model.NewIntVar(
            op["start_lb"],
            ub,
            f"s_{key}"
        )

        # Creating ends variable
        ends[key] = model.NewIntVar(
            0,
            range,
            f"e_{key}"
        )

        # end time = start time + duration
        model.Add(ends[key] == starts[key] + op["duration"])

        # Creating the interval variable [start, end]
        intervals[key] = model.NewIntervalVar(
            starts[key],
            op["duration"],
            ends[key],
            f"int_{key}"
        )

    # Fix CP-SAT variables to the given solution
    # Checks the solution from DISPLIB rather than optimizing
    for key, time in start_times.items():
        if key in starts:
            model.Add(starts[key] == time)

    # 1. Precedence constraints
    # Only check precedence between operations present in solution
    for key in active_ops:
        t_id, o_id = key
        op = ops[key]

        for succ in op["successors"]:
            succ_key = (t_id, succ)

            if succ_key in active_ops:
                # start(successor) >= end(current operation)
                model.Add(starts[succ_key] >= ends[key])

    # 2. Resource constraints
    # Two operations cannot use the same resource concurrently
    resource_usage = group_by_resource({
        key: ops[key] for key in active_ops
    })

    for resource, keys in resource_usage.items():
        # Intervals using the same resource cannot overlap
        model.AddNoOverlap([intervals[k] for k in keys])

    # Solve model
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 15

    status = solver.Solve(model)

    if status in [cp_model.FEASIBLE, cp_model.OPTIMAL]:
        return 0
    else:
        return 1