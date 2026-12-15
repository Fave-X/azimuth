"""Nexus lane policy: which task goes to which model lane.

One source of truth. `auto` is passed to the API unchanged -- resolving it
client-side would discard the router's value and make the routing log a fiction.
"""

from __future__ import annotations

from enum import StrEnum


class Lane(StrEnum):
    AUTO = "auto"
    FAST = "ultrafast"


# Task -> lane. Changing a lane is a one-line change here, nowhere else.
TASK_LANE: dict[str, Lane] = {
    "plan": Lane.AUTO,
    "decide": Lane.AUTO,
    "query_gen": Lane.FAST,
    "synthesize": Lane.FAST,
    "repair": Lane.FAST,
    "followup": Lane.AUTO,
}


def lane_for(task: str) -> Lane:
    return TASK_LANE.get(task, Lane.AUTO)
