import os
import subprocess

from cp_sat import solve_with_cp_sat

#Importing the utility functions
from utils import (
    build_operation_index,
    load_solution_events,
    group_by_resource,
    load_json,
    get_release_time,
    write_results_csv,
    write_candidate_solution
)

#Specifying the base directory
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

#Specifying the problem and solution directory
PROBLEM_DIR = "problem_set"
SOLUTION_DIR = "solution_set"

#Diretory for the DISPLIB verifier file
VERIFIER_FILE = os.path.join(BASE_DIR, "displib_verify.py")

#Precheck to ensure all the data obtained from the JSON file is valid
def manual_check(ops, start_times):
    errors = []

    #1. Checking the time bounds
    for key, op in ops.items():
        if key not in start_times:
            continue

        s = start_times[key]
        #Checks if the start time is less than the earliest start time
        if s < op["start_lb"]:
            errors.append(f"{key} violates start_lb: {s} < {op['start_lb']}")

        #Checks if the start time is greater than the latest start time
        if op["start_ub"] != float("inf") and s > op["start_ub"]:
            errors.append(f"{key} violates start_ub: {s} > {op['start_ub']}")

    #2. Checking precedence constraints
    for (t_id, o_id), op in ops.items():
        if (t_id, o_id) not in start_times:
            continue
        #Total time of an operation(end = start + duration)
        end_current = start_times[(t_id, o_id)] + int(op["duration"])

        for succ in op["successors"]:
            succ_key = (t_id, succ)

            #An operation may not have a successor
            if succ_key not in start_times:
                continue

            #If the start time of the next operation is less than the end time of the current operation
            if start_times[succ_key] < end_current:
                errors.append(
                    f"Precedence violation: train {t_id}, op {o_id} ends at "
                    f"{end_current}, but successor op {succ} starts at "
                    f"{start_times[succ_key]}"
                )

    #3. Checking resource conflicts
    resource_usage = group_by_resource(ops)

    for resource, keys in resource_usage.items():
        intervals = []

        for key in keys:
            if key not in start_times:
                continue

            s = start_times[key]
            duration = int(ops[key]["duration"])
            release_time = get_release_time(ops[key], resource)
            #e is the end time of an operation
            #it takes into account the start, duration and release time of a resource
            e = s + duration + release_time

            intervals.append((s, e, key))

        intervals.sort()

        for i in range(len(intervals) - 1):
            s1, e1, key1 = intervals[i]
            s2, e2, key2 = intervals[i + 1]
            #Checks if there is a resource conflict
            #If the next successor operation starts before the end of the current operation
            if e1 > s2:
                errors.append(
                    f"Resource conflict on {resource}: "
                    f"{key1} [{s1}, {e1}) overlaps "
                    f"{key2} [{s2}, {e2})"
                )

    return errors

#DISPLIB verifier to check if the program meets the specifications
def run_official_verifier(problem_file, solution_file):
    result = subprocess.run(
        [
            "python",
            VERIFIER_FILE,
            problem_file,
            solution_file,
        ],
        text=True,
        capture_output=True,
    )

    print(result.stdout)

    if result.stderr:
        print(result.stderr)

    return result.returncode


def main():
    #Specifying the path for the problem directory
    problem_path = os.path.join(BASE_DIR, PROBLEM_DIR)
    #Specifyig the path for the solution directory
    solution_path = os.path.join(BASE_DIR, SOLUTION_DIR)

    #Making a directory for the solution path(usually checks if none exists)
    os.makedirs(solution_path, exist_ok=True)

    #Specifying a directory for the csv file that will store the objective values
    csv_file = os.path.join(solution_path, "objective_values.csv")

    results = []

    feasible_count = 0
    verified_count = 0

    for filename in os.listdir(problem_path):
        if not filename.endswith(".json"):
            continue

        print("\n==============================")
        print(f"Processing problem: {filename}")
        print("==============================")

        problem_file = os.path.join(problem_path, filename)

        result_row = {
            "problem_file": filename,
            "objective_value": "",
        }

        try:
            #loading a problem instance
            problem = load_json(problem_file)
            ops = build_operation_index(problem)

            print(f"Loaded {len(problem['trains'])} trains")
            print(f"Loaded {len(ops)} operations")

            #Solving the problem instance with a time limit of 5 minutes for each
            solution = solve_with_cp_sat(
                problem,
                time_limit=300,
                workers=8,
                relative_gap=0.30,
                extra_headway_buffer=0,
                same_time_safety_gap=1,
            )

            if solution is None:
                print(f"No feasible solution found for {filename}")
                result_row["solver_status"] = "no_solution"
                results.append(result_row)
                continue

            feasible_count += 1

            result_row["solver_status"] = "feasible"
            result_row["objective_value"] = solution["objective_value"]

            start_times = load_solution_events(solution)

            print(f"Generated {len(solution['events'])} solution events")
            print(f"Objective value: {solution['objective_value']}")
            print(f"Successful solves so far: {feasible_count}")

            #Performing the manual check to ensure no errors exist in the logic
            errors = manual_check(ops, start_times)

            if errors:
                print("\nManual model check found errors:")

                for err in errors[:20]:
                    print(" -", err)

                if len(errors) > 20:
                    print(f"... and {len(errors) - 20} more errors")

                result_row["manual_check"] = "failed"
                results.append(result_row)
                continue

            print("\nManual model check passed.")
            result_row["manual_check"] = "passed"

            output_filename = filename.replace(
                ".json",
                "_candidate_solution.json"
            )

            output_file = os.path.join(solution_path, output_filename)

            candidate_file = write_candidate_solution(solution, output_file)

            result_row["solution_file"] = candidate_file

            print(f"Solution saved to: {candidate_file}")

            print("\nRunning official DISPLIB verifier...\n")

            #Running the official displib verifier to ensure the solution generated meets specifications
            code = run_official_verifier(problem_file, candidate_file)

            if code == 0:
                verified_count += 1
                result_row["official_verifier"] = "passed"
                print(f"Official verification passed for {filename}")
            else:
                result_row["official_verifier"] = "failed"
                print(f"Official verification failed for {filename}")

            results.append(result_row)

        except Exception as e:
            print(f"Error processing {filename}: {e}")
            print("Continuing to next file...")

            result_row["solver_status"] = f"error: {e}"
            results.append(result_row)

    #Writing the objective value into a csv file
    write_results_csv(results, csv_file)

    print("\n==============================")
    print(f"Total feasible CP-SAT solves: {feasible_count}")
    print(f"Total officially verified solutions: {verified_count}")
    print(f"CSV saved to: {csv_file}")
    print("==============================")


if __name__ == "__main__":
    main()