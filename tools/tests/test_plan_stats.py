from plan_stats import count_changes, summary


def rc(*actions):
    return {"address": "x", "change": {"actions": list(actions)}}


def test_counts_like_terraform():
    plan = {"resource_changes": [
        rc("create"), rc("create"), rc("update"), rc("delete"),
        rc("delete", "create"), rc("create", "delete"), rc("no-op"), rc("read"), rc("forget"),
    ]}
    counts = count_changes(plan)
    assert counts == {"add": 4, "change": 1, "destroy": 3, "forget": 1, "resources": 7}
    assert summary(counts) == "4 to add, 1 to change, 3 to destroy, 1 to forget"


def test_empty_plan():
    counts = count_changes({"format_version": "1.2"})
    assert counts["resources"] == 0
    assert summary(counts) == "0 to add, 0 to change, 0 to destroy"
