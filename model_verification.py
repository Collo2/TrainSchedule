import os
import json
import subprocess
from utils import build_operation_index, load_solution_events, group_by_resource
from CP_SAT import cp_sat_check

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

#Loading the JSON Files
def load_json(filename):
    path = os.path.join(BASE_DIR, filename)
    with open(path, "r") as f:
        return json.load(f)

#Loading the JSON Files
PROBLEM_FILE = "nor1_critical_0.json"
SOLUTION_FILE = "nor1_critical_0_wub.json"

VERIFIER_FILE = "displib_verify.py"
OUTPUT_FILE = "candidate_solution.json"

#Python pre-verification before passing to displib_verify.py
def manual_check(ops, start_times):

    errors = []
    #
    # # 1. Check every operation has a start time
    # for key in ops:
    #     #If an operation does not have a start time
    #     if key not in start_times:
    #         errors.append(f"Missing start time for train {key[0]}, operation {key[1]}")

    # 2. Check time bounds
    "Checks if start time of op2 is greater than op1 given that op1 precedes op2"
    for key, op in ops.items():
        if key not in start_times:
            continue

        s = start_times[key]
        "Start time should not be less than earliest start time(start_lb)"
        if s < op["start_lb"]:
            errors.append(f"{key} violates start_lb: {s} < {op['start_lb']}")
        "Start time should not be greater than latest start time(start_ub)"
        if op["start_ub"] != float("inf") and s > op["start_ub"]:
            errors.append(f"{key} violates start_ub: {s} > {op['start_ub']}")

     # 3. Check precedence constraints(ensures operation1 -> operation2 -> operation3)
    "operation2 can only start after operation1 finishes"
    for (t_id, o_id), op in ops.items():
        if (t_id, o_id) not in start_times:
            continue
        "Finding the start time of the next operation"
        s_current = start_times[(t_id, o_id)]
        end_current = s_current + op["duration"]
        #Looping through the various successors of an operation
        "Every operation has a successor apart from the exit operation"
        for succ in op["successors"]:
            succ_key = (t_id, succ)

            #Checking the start time of the next operation
            if succ_key not in start_times:
                continue

            #Finding the start time of the successor of an operation
            s_successor = start_times[succ_key]

            #Checking if the start time of the successor operation is greater than the end
            #time of the current operation if not, error
            if s_successor < end_current:
                errors.append(
                    f"Precedence violation: train {t_id}, op {o_id} ends at "
                    f"{end_current}, but successor op {succ} starts at {s_successor}"
                )

    # 4. Check resource conflicts using fixed durations
    "Ensures no two operations are using the same resource at the same time"
    #Grouping operations that share the same resource
    resource_usage = group_by_resource(ops)

    for resource, keys in resource_usage.items():
        intervals = []

        #Creating an interval foreach resource sharing the same resource[start_time, end_time]
        for key in keys:
            if key not in start_times:
                continue

            #Obtaining the time an operation takes with a resource
            s = start_times[key]
            e = s + ops[key]["duration"]
            intervals.append((s, e, key))

        intervals.sort()
          #Compares the start and end of operations
        for i in range(len(intervals) - 1):
            s1, e1, key1 = intervals[i]
            s2, e2, key2 = intervals[i + 1]

            "If the start time of the second operation is earlier than the end time of the first we have an error"
            if e1 > s2:
                errors.append(
                    f"Resource conflict on {resource}: {key1} [{s1}, {e1}) "
                    f"overlaps {key2} [{s2}, {e2})"
                )

    return errors

#Function for solving the solution into the JSON file
"Displays warning if objective_value is missing"
def write_candidate_solution(solution):
    #Create a new dictionary
    candidate = {
        "events": solution["events"]
    }

    #Adding the objective value
    if "objective_value" in solution:
        candidate["objective_value"] = solution["objective_value"]

    #Writing to the output file
    with open(OUTPUT_FILE, "w") as f:
        json.dump(candidate, f, indent=2)

    return OUTPUT_FILE

#Solving using the diplib_verify.py
def run_official_verifier(problem_file, solution_file):
    result = subprocess.run(
        ["python", VERIFIER_FILE, problem_file, solution_file],
        text=True,
        capture_output=True
    )

    print(result.stdout)

    if result.stderr:
        print(result.stderr)

    return result.returncode


def main():
    problem = load_json(PROBLEM_FILE)
    solution = load_json(SOLUTION_FILE)

    ops = build_operation_index(problem)
    start_times = load_solution_events(solution)

    print(f"Loaded {len(problem['trains'])} trains")
    print(f"Loaded {len(ops)} operations")
    print(f"Loaded {len(solution['events'])} solution events")

#Manual Checking of Errors
    errors = manual_check(ops, start_times)

    if errors:
        print("\nManual model check found errors:")
        for err in errors[:20]:
            print(" -", err)

        if len(errors) > 20:
            print(f"... and {len(errors) - 20} more errors")
    else:
        print("\nManual model check passed.")

    candidate_file = write_candidate_solution(solution)

    #Using CP_SAT for solution checking
    print("\nRunning CP-SAT verification...\n")
    cp_code = cp_sat_check(problem, solution)

    if cp_code == 0:
        print("CP-SAT verification passed.")
    else:
        print("CP-SAT verification failed.")

    #Checking Solution Using displib_verify.py
    print("\nRunning official DISPLIB verifier...\n")
    code = run_official_verifier(PROBLEM_FILE, candidate_file)

    if code == 0:
        print("Official verification passed.")
    else:
        print("Official verification failed.")


if __name__ == "__main__":
    main()