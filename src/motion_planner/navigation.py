"""Collision-free chassis routes around the padded chessboard."""

from __future__ import annotations

import heapq
import math

from src.core.config import AppConfig
from src.core.errors import NavigationError
from src.core.geometry import segment_intersects_board
from src.core.types import AlignToZone, Pose2D, StandingZone


def _shortest_path(nodes: list[Pose2D], cfg: AppConfig, start: int, goal: int) -> list[int]:
    graph: list[list[tuple[float, int]]] = [[] for _ in nodes]
    for i, first in enumerate(nodes):
        for j in range(i + 1, len(nodes)):
            second = nodes[j]
            if segment_intersects_board(first, second, cfg):
                continue
            distance = math.hypot(second.x - first.x, second.y - first.y)
            graph[i].append((distance, j))
            graph[j].append((distance, i))

    distances = [math.inf] * len(nodes)
    previous: list[int | None] = [None] * len(nodes)
    distances[start] = 0.0
    queue = [(0.0, start)]
    while queue:
        distance, node = heapq.heappop(queue)
        if distance != distances[node]:
            continue
        if node == goal:
            break
        for cost, neighbor in graph[node]:
            candidate = distance + cost
            if candidate < distances[neighbor]:
                distances[neighbor] = candidate
                previous[neighbor] = node
                heapq.heappush(queue, (candidate, neighbor))

    if not math.isfinite(distances[goal]):
        raise NavigationError("No collision-free route exists around the board")
    path = [goal]
    while path[-1] != start:
        parent = previous[path[-1]]
        if parent is None:
            raise NavigationError("No collision-free route exists around the board")
        path.append(parent)
    return list(reversed(path))


def plan_perimeter_waypoints(
    start: Pose2D,
    goal: Pose2D,
    cfg: AppConfig,
    *,
    transit_side: str | None = None,
    clearance_m: float = 0.05,
) -> tuple[Pose2D, ...]:
    """Plan route waypoints outside the board's padded exclusion rectangle.

    The returned sequence includes the goal. The selected left/right side is
    guaranteed as a gate in the route, which makes the configured transit side
    deterministic even when both perimeter routes have equal length.
    """
    if transit_side is None:
        transit_side = cfg.transit_side
    if transit_side not in ("left", "right"):
        raise NavigationError("transit_side must be 'left' or 'right'")
    if not isinstance(start, Pose2D) or not isinstance(goal, Pose2D):
        raise NavigationError("Route start and goal must be Pose2D values")
    if not isinstance(clearance_m, (int, float)) or isinstance(clearance_m, bool):
        raise NavigationError("clearance_m must be a finite non-negative number")
    if not math.isfinite(clearance_m) or clearance_m <= 0:
        raise NavigationError("clearance_m must be a positive finite number")

    half = 4 * cfg.square_size_m + cfg.board_margin_m
    outside = half + float(clearance_m)
    if abs(start.x) <= half and abs(start.y) <= half:
        raise NavigationError("Route starts inside the board exclusion area")
    if abs(goal.x) <= half and abs(goal.y) <= half:
        raise NavigationError("Route ends inside the board exclusion area")

    corners = [
        Pose2D(-outside, -outside, 0),
        Pose2D(outside, -outside, 0),
        Pose2D(outside, outside, 0),
        Pose2D(-outside, outside, 0),
    ]
    gate = Pose2D(-outside if transit_side == "left" else outside, 0.0, 0.0)
    nodes = [start, goal, *corners, gate]
    gate_index = len(nodes) - 1
    first_leg = _shortest_path(nodes, cfg, 0, gate_index)
    second_leg = _shortest_path(nodes, cfg, gate_index, 1)
    indices = first_leg + second_leg[1:]

    # Drop repeated/collinear goal duplicates, preserve the requested final yaw.
    waypoints: list[Pose2D] = []
    for index in indices[1:]:
        point = nodes[index]
        if waypoints and math.isclose(point.x, waypoints[-1].x) and math.isclose(point.y, waypoints[-1].y):
            continue
        waypoints.append(Pose2D(point.x, point.y, goal.yaw_deg if index == 1 else point.yaw_deg))
    if not waypoints or waypoints[-1].x != goal.x or waypoints[-1].y != goal.y:
        waypoints.append(goal)
    else:
        waypoints[-1] = goal
    return tuple(waypoints)


def alignment_step(
    zone: StandingZone,
    *,
    max_attempts: int = 3,
    tol_xy_m: float = 0.005,
    tol_yaw_deg: float = 2.0,
) -> AlignToZone:
    """Create the shared command that performs one zone-alignment step."""
    if not isinstance(zone, StandingZone):
        raise NavigationError(f"Unknown standing zone: {zone!r}")
    if type(max_attempts) is not int or max_attempts < 1:
        raise NavigationError("max_attempts must be a positive integer")
    if (not all(isinstance(value, (int, float)) and not isinstance(value, bool)
                and math.isfinite(value) and value > 0
                for value in (tol_xy_m, tol_yaw_deg))):
        raise NavigationError("Alignment tolerances must be positive finite numbers")
    return AlignToZone(zone, max_attempts, float(tol_xy_m), float(tol_yaw_deg))


plan_alignment_step = alignment_step

__all__ = ["plan_perimeter_waypoints", "alignment_step", "plan_alignment_step"]
