from collections import defaultdict
"""
    Convert DISPLIB trains into a Python model:
    operation key = (train_id, operation_id)
    """
def build_operation_index(problem):

    ops = {}

    #Looping over all the trains
    for t_id, train in enumerate(problem["trains"]):
        #Looping over the operations of each train
        for o_id, op in enumerate(train):
            #Creating a key to encode the train no and operation no
            key = (t_id, o_id)
            #Storing operation data
            ops[key] = {
                "train": t_id,
                "operation": o_id,
                "start_lb": op.get("start_lb", 0),
                "start_ub": op.get("start_ub", float("inf")),
                "duration": op.get("min_duration", 0),
                "resources": [r["resource"] for r in op.get("resources", [])],
                "successors": op.get("successors", []),
            }

    return ops

#Creating a dict for the start times of the events
"start_times[(train, operation)] = time"
def load_solution_events(solution):

    start_times = {}

    for event in solution["events"]:
        key = (event["train"], event["operation"])
        start_times[key] = event["time"]

    return start_times

#Groups operations that use the same resource together into a dict
def group_by_resource(ops):
    resource_usage = defaultdict(list)

    for key, op in ops.items():
        for resource in op["resources"]:
            resource_usage[resource].append(key)

    return resource_usage
