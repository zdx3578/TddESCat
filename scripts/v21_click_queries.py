"""Rebind local click questions to the public screen before the action."""
from scripts.v14_click_binding import click_partition, click_site
from scripts.v20_target_audit import require
from tests.bench.v14_numeric_process import digest


def check_click_queries(batch, action, frame):
    version = batch.get("click_query_version")
    if "click_query_version" in batch:
        require(type(version) is int and version == 1 and not batch["transfer"], "Invalid click question protocol")
    seen = set()
    partition = None
    for row in batch["attempts"]:
        request = row["request"]
        if request["use"] != "local_effect" or request["action"]["id"] != 6:
            continue
        command = request["action"]
        require(version == 1 and set(command) == {"id", "x", "y"} and type(command["id"]) is int
                and all(type(command[k]) is int and 0 <= command[k] < 64 for k in ("x", "y")),
                "Local click query has no exact public command")
        if partition is None:
            partition = click_partition(frame)
        point = (command["x"], command["y"])
        site = click_site(partition, list(point), digest)
        expected = dict(use="local_effect", action=command, level=request["level"], window="final", site=site)
        require(point not in seen and digest(request) == digest(expected) and len(row["bindings"]) == 1,
                "Changed public click role or duplicate local vote")
        seen.add(point)
        binding = row["bindings"][0]
        require(command == binding["action"] and binding["reason"] == row["reason"],
                "Local click command or outcome changed")
        if site["kind"] != "object":
            require(command == action and row["reason"] == "click_role_unproved" and
                    not any(binding[k] for k in ("readers", "reads", "producers", "rejections")),
                    "Ambiguous click acquired a local effect")
    if version and action["id"] == 6:
        require((action["x"], action["y"]) in seen, "Missing local question for selected click")
