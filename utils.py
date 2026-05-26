import os
import json
import csv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

#Function to load a JSON file
def load_json(filename):
    if os.path.isabs(filename):
        path = filename
    else:
        path = os.path.join(BASE_DIR, filename)

    with open(path, "r") as f:
        return json.load(f)

#Function to save a JSON file
def save_json(data, filename):
    path = os.path.join(BASE_DIR, filename)

    os.makedirs(os.path.dirname(path), exist_ok=True)

    with open(path, "w") as f:
        json.dump(data, f, indent=2)

#Function to build a dictionary from the problem instance file
def build_operation_index(problem):
    ops = {}

    for t_id, train in enumerate(problem["trains"]):
        for o_id, op in enumerate(train):
            key = (t_id, o_id)

            resources = []

            for r in op.get("resources", []):
                resources.append({
                    "resource": r["resource"],
                    "release_time": int(r.get("release_time", 0)),
                })

            start_ub = op.get("start_ub", float("inf"))

            ops[key] = {
                "train": t_id,
                "operation": o_id,
                "start_lb": int(op.get("start_lb", 0)),
                "start_ub": start_ub,
                "duration": int(op.get("min_duration", 0)),
                "resources": resources,
                "successors": op.get("successors", []),
            }

    return ops

#Function to load the solution of a problem instance
def load_solution_events(solution):
    start_times = {}

    for event in solution["events"]:
        key = (event["train"], event["operation"])
        start_times[key] = event["time"]

    return start_times

#Function to group operations that share the same resource together
def group_by_resource(ops):
    resource_usage = {}

    for key, op in ops.items():
        seen = set()

        for r in op["resources"]:
            resource = r["resource"]

            if resource not in seen:
                resource_usage.setdefault(resource, []).append(key)
                seen.add(resource)

    return resource_usage

#Function to get the time an operation takes to release a resource
def get_release_time(op, resource):
    for r in op["resources"]:
        if r["resource"] == resource:
            return int(r.get("release_time", 0))

    return 0

#Function for calculating the total time it takes for the completion of an operation
def total_time(ops):
    latest_start_time = 0
    total_duration = 0

    for op in ops.values():
        total_duration += int(op["duration"])

        if op["start_ub"] != float("inf"):
            latest_start_time = max(latest_start_time, int(op["start_ub"]))
        else:
            latest_start_time = max(latest_start_time, int(op["start_lb"]))

    return latest_start_time + total_duration

#Function to write the objective value, problem instance name to a csv file which can later be used for graphing
def write_results_csv(results, csv_file):

    with open(csv_file, "w", newline="") as f:
        writer = csv.writer(f)

        # CSV header
        writer.writerow([
            "problem_instance",
            "objective_value",
        ])

        # CSV rows
        for row in results:
            writer.writerow([
                row["problem_file"],
                row["objective_value"],
            ])

#Function to write the solution obtained into a JSON file
def write_candidate_solution(solution, output_file):
    candidate = {
        "objective_value": solution["objective_value"],
        "events": solution["events"],
    }

    with open(output_file, "w") as f:
        json.dump(candidate, f, indent=2)

    return output_file

#Function to show that if an operation B is a successor of A
#A is a predecessor of A(A comes before B)
def build_predecessors(ops):
    predecessors = {key: [] for key in ops}

    for key, op in ops.items():
        train_id, _ = key

        for successor_id in op["successors"]:
            successor_key = (train_id, successor_id)

            if successor_key in ops:
                predecessors[successor_key].append(key)

    return predecessors

