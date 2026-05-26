from ortools.sat.python import cp_model

from utils import (
    build_operation_index,
    group_by_resource,
    total_time,
    get_release_time,
    build_predecessors
)

#Function to create the variables
def create_variables(model, ops, horizon):
    #start time
    start = {}
    #end time
    end = {}
    #Shows if the current operation is active
    active = {}

    for key, op in ops.items():
        duration = int(op["duration"])
        lb = int(op["start_lb"])

        if op["start_ub"] == float("inf"):
            ub = horizon
        else:
            ub = min(int(op["start_ub"]), horizon)

        #latest start time > earliest start time(error)
        if ub < lb:
            raise ValueError(f"Infeasible bounds for operation {key}: lb={lb}, ub={ub}")

        active[key] = model.NewBoolVar(f"active_t{key[0]}_o{key[1]}")

        start[key] = model.NewIntVar(
            lb,
            ub,
            f"start_t{key[0]}_o{key[1]}",
        )

        end[key] = model.NewIntVar(
            lb,
            horizon,
            f"end_t{key[0]}_o{key[1]}",
        )

        #time for an operation (end time = start time + duration)
        model.Add(
            end[key] >= start[key] + duration
        ).OnlyEnforceIf(active[key])

        #start time cannot b equal to the end time
        model.Add(
            end[key] == start[key]
        ).OnlyEnforceIf(active[key].Not())

    return start, end, active

#Function to make the first operation of a train to be active
def add_entry_constraints(model, ops, active):
    train_to_ops = {}

    for key in ops:
        train_to_ops.setdefault(key[0], []).append(key)

    for train_id, keys in train_to_ops.items():
        first_op = min(keys, key=lambda k: k[1])
        model.Add(active[first_op] == 1)

#Function to select a path for each train
#it selects one successor path to take
def add_route_constraints(model, ops, active, start, end):
    for key, op in ops.items():
        train_id, _ = key
        duration = int(op["duration"])

        successor_keys = [
            (train_id, successor_id)
            for successor_id in op["successors"]
            if (train_id, successor_id) in ops
        ]

        if successor_keys:
            model.AddExactlyOne(
                active[succ_key] for succ_key in successor_keys
            ).OnlyEnforceIf(active[key])

            for succ_key in successor_keys:
                model.Add(
                    start[succ_key] >= start[key] + duration
                ).OnlyEnforceIf([
                    active[key],
                    active[succ_key],
                ])

                model.Add(
                    end[key] == start[succ_key]
                ).OnlyEnforceIf([
                    active[key],
                    active[succ_key],
                ])

        else:
            model.Add(
                end[key] == start[key] + duration
            ).OnlyEnforceIf(active[key])

#Function that allows an operation to be active only if its predecessor is active
def add_predecessor_constraints(model, predecessors, active):
    for key, preds in predecessors.items():
        if preds:
            model.AddBoolOr(
                [active[pred] for pred in preds]
            ).OnlyEnforceIf(active[key])

#Function to add the DISPLIB resource constraints
#It prevents two trains from using the same resource at the same time
def add_displib_resource_constraints(
    model,
    ops,
    active,
    start,
    end,
    resource_usage,
    extra_headway_buffer=0,
    #safety gap gives a +1s allowance for each operation to ensure no conflicts occur
    same_time_safety_gap=1,
):
    for resource, keys in resource_usage.items():
        unique_keys = list(dict.fromkeys(keys))

        for i in range(len(unique_keys)):
            for j in range(i + 1, len(unique_keys)):
                key_i = unique_keys[i]
                key_j = unique_keys[j]

                if key_i[0] == key_j[0]:
                    continue

                order_ij = model.NewBoolVar(
                    f"order_{resource}_t{key_i[0]}o{key_i[1]}_t{key_j[0]}o{key_j[1]}"
                )

                release_i = get_release_time(ops[key_i], resource)
                release_j = get_release_time(ops[key_j], resource)

                gap_i = release_i + extra_headway_buffer + same_time_safety_gap
                gap_j = release_j + extra_headway_buffer + same_time_safety_gap

                model.Add(
                    start[key_j] >= end[key_i] + gap_i
                ).OnlyEnforceIf([
                    active[key_i],
                    active[key_j],
                    order_ij,
                ])

                model.Add(
                    start[key_i] >= end[key_j] + gap_j
                ).OnlyEnforceIf([
                    active[key_i],
                    active[key_j],
                    order_ij.Not(),
                ])

#Function to obtain the objective value
def add_displib_objective(model, problem, start, active, ops, horizon):
    #Creating a list for all the costs
    cost_terms = []

    #Looping through all the objective entries
    for i, comp in enumerate(problem.get("objective", [])):
        #allowing on the objective type - op_delay
        if comp.get("type") != "op_delay":
            continue

        #obtaining a train and its operation
        key = (
            int(comp["train"]),
            int(comp["operation"]),
        )

        #skipping invalid operations
        if key not in ops:
            continue

        #reading the objective parameters
        #delay starts after the threshold time
        #cost = increment + coeff * delay
        threshold = int(comp.get("threshold", 0))
        #incremerent - fixed penalty
        increment = int(comp.get("increment", 0))
        #coefficient - penalty per unit delay
        coeff = int(comp.get("coeff", 0))

        #delay variable - shows how late an operation is
        #late_amount = max(0, start - threshold)
        late_amount = model.NewIntVar(
            0,
            horizon,
            f"late_amount_obj{i}_t{key[0]}_o{key[1]}",
        )

        #Create a variable to show that an operation is late or not late
        #1 - operation is late
        #0 - operation is not late
        is_late = model.NewBoolVar(
            f"is_late_obj{i}_t{key[0]}_o{key[1]}"
        )

        #Variable to store the total penalty for one operation
        component_cost = model.NewIntVar(
            0,
            increment + coeff * horizon,
            f"cost_obj{i}_t{key[0]}_o{key[1]}",
        )

        #If an operation is not selected it contributes 0 to the penalty, is not late and component cost
        model.Add(late_amount == 0).OnlyEnforceIf(active[key].Not())
        model.Add(is_late == 0).OnlyEnforceIf(active[key].Not())
        model.Add(component_cost == 0).OnlyEnforceIf(active[key].Not())

        #defining the delay amount
        model.Add(late_amount >= start[key] - threshold).OnlyEnforceIf(active[key])
        #ensures non-negative delay
        model.Add(late_amount >= 0).OnlyEnforceIf(active[key])

        #if is_late is 1 then the operation is late
        model.Add(start[key] >= threshold).OnlyEnforceIf([
            active[key],
            is_late,
        ])

        #if is_late is 0 then the operation is on time
        model.Add(start[key] < threshold).OnlyEnforceIf([
            active[key],
            is_late.Not(),
        ])

        #computing the component cost
        #cost =  fixed penalty + delay penalty
        model.Add(
            component_cost == increment * is_late + coeff * late_amount
        ).OnlyEnforceIf(active[key])

        #adding the operational cost to the total objective
        cost_terms.append(component_cost)

    #if no objective entries exist in the problem instance
    #no delay objectives
    if not cost_terms:
        total_cost = model.NewIntVar(0, 0, "total_cost")
        model.Add(total_cost == 0)
    else:
        #stores the sum of all the penalties (fixed + delay)
        total_cost = model.NewIntVar(
            0,
            sum(horizon * 1000000 for _ in cost_terms),
            "total_cost",
        )

        #sum of all operations costs
        model.Add(total_cost == sum(cost_terms))

    #minimizing the total cost with CP-SAT
    model.Minimize(total_cost)

    return total_cost

#Function to extract the final solution
def extract_solution(solver, ops, active, start, total_cost):
    events = []

    for key in ops:
        if solver.Value(active[key]) == 1:
            events.append({
                "train": key[0],
                "operation": key[1],
                "time": int(solver.Value(start[key])),
            })

    events.sort(key=lambda e: (e["time"], e["train"], e["operation"]))

    return {
        "objective_value": int(solver.Value(total_cost)),
        "events": events,
    }

#Function to solve using CP-SAT
def solve_with_cp_sat(
    problem,
    time_limit=300,
    workers=8,
    relative_gap=0.30,
    extra_headway_buffer=0,
    same_time_safety_gap=1,
):
    ops = build_operation_index(problem)
    resource_usage = group_by_resource(ops)
    predecessors = build_predecessors(ops)
    horizon = int(total_time(ops))

    model = cp_model.CpModel()

    try:
        start, end, active = create_variables(
            model,
            ops,
            horizon,
        )
    except ValueError as e:
        print(e)
        return None

    add_entry_constraints(
        model,
        ops,
        active,
    )

    add_route_constraints(
        model,
        ops,
        active,
        start,
        end,
    )

    add_predecessor_constraints(
        model,
        predecessors,
        active,
    )

    add_displib_resource_constraints(
        model=model,
        ops=ops,
        active=active,
        start=start,
        end=end,
        resource_usage=resource_usage,
        extra_headway_buffer=extra_headway_buffer,
        same_time_safety_gap=same_time_safety_gap,
    )

    total_cost = add_displib_objective(
        model=model,
        problem=problem,
        start=start,
        active=active,
        ops=ops,
        horizon=horizon,
    )

    solver = cp_model.CpSolver()

    solver.parameters.max_time_in_seconds = time_limit
    solver.parameters.num_search_workers = workers
    solver.parameters.relative_gap_limit = relative_gap
    solver.parameters.log_search_progress = False

    status = solver.Solve(model)

    if status not in [cp_model.OPTIMAL, cp_model.FEASIBLE]:
        print("No feasible solution found.")
        print("CP-SAT status:", solver.StatusName(status))
        return None

    solution = extract_solution(
        solver,
        ops,
        active,
        start,
        total_cost,
    )

    #whether a solution is found
    print("CP-SAT status:", solver.StatusName(status))
    #delay cost
    print("CP-SAT objective value:", solution["objective_value"])
    #no of selected operations
    print("Generated active events:", len(solution["events"]))
    #actual time taken to solve
    print("Wall time:", solver.WallTime())

    return solution