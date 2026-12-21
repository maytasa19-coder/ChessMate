"""Board-side assignment and off-board storage-slot lookup helpers."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from src.core.config import AppConfig
from src.core.errors import ConfigError
from src.core.types import Pose3D, StandingZone


GraveyardSlots = Mapping[StandingZone, Sequence[Pose3D]]
PromotionQueenSlots = Mapping[StandingZone, Pose3D | Sequence[Pose3D]]


def square_to_zone(
    square: str,
    cfg: AppConfig,
    overlap_preference: StandingZone | str | None = None,
    *,
    overlap_ranks: int = 0,
) -> StandingZone:
    """Map a chess square to the robot's near/far working half.

    ``zone_rank_boundary`` is interpreted as the number of ranks reachable
    from the robot's side. White plays from rank 1; when the robot plays black,
    its near side is rank 8. An optional overlap band can be introduced around
    that split; the configured preference (or argument) resolves squares in
    that band. Without a preference, the normal boundary assignment wins.
    """
    if (not isinstance(square, str) or len(square) != 2 or square[0] not in "abcdefgh"
            or square[1] not in "12345678"):
        raise ValueError(f"Invalid square: {square!r}")
    if type(overlap_ranks) is not int or overlap_ranks < 0:
        raise ValueError("overlap_ranks must be a non-negative integer")
    boundary = cfg.zone_rank_boundary
    if type(boundary) is not int or not 1 <= boundary <= 7:
        raise ConfigError("zone_rank_boundary must be an integer from 1 to 7")

    rank = int(square[1])
    near = rank <= boundary if cfg.robot_plays_white else rank > 8 - boundary
    default_preference = getattr(cfg, "overlap_preference", None)
    preference = overlap_preference if overlap_preference is not None else default_preference
    if preference is not None:
        try:
            preference = preference if isinstance(preference, StandingZone) else StandingZone(preference)
        except (TypeError, ValueError) as exc:
            raise ConfigError(f"Invalid overlap preference: {preference!r}") from exc
        if overlap_ranks:
            if cfg.robot_plays_white:
                in_overlap = boundary - overlap_ranks < rank <= boundary + overlap_ranks
            else:
                split = 8 - boundary
                in_overlap = split - overlap_ranks < rank <= split + overlap_ranks
            if in_overlap:
                return preference
    return StandingZone.NEAR_SIDE if near else StandingZone.FAR_SIDE


def graveyard_slot(
    zone: StandingZone,
    index: int,
    slots: GraveyardSlots,
) -> Pose3D:
    """Return the indexed graveyard pose for *zone*, raising on bad config."""
    if not isinstance(zone, StandingZone):
        raise ConfigError(f"Invalid graveyard zone: {zone!r}")
    if type(index) is not int or index < 0:
        raise ConfigError("Graveyard slot index must be a non-negative integer")
    try:
        pose = slots[zone][index]
    except (KeyError, IndexError, TypeError) as exc:
        raise ConfigError(f"No graveyard slot {index} configured for {zone.value}") from exc
    if not isinstance(pose, Pose3D):
        raise ConfigError("Graveyard slots must be Pose3D values")
    return pose


def promotion_queen_slot(zone: StandingZone, slots: PromotionQueenSlots) -> Pose3D:
    """Return the configured spare-Queen pose for the promotion zone."""
    if not isinstance(zone, StandingZone):
        raise ConfigError(f"Invalid promotion zone: {zone!r}")
    try:
        configured = slots[zone]
    except (KeyError, TypeError) as exc:
        raise ConfigError(f"No spare-Queen slot configured for {zone.value}") from exc
    if isinstance(configured, Pose3D):
        return configured
    if not isinstance(configured, Sequence) or isinstance(configured, (str, bytes)) or not configured:
        raise ConfigError(f"Invalid spare-Queen slot configured for {zone.value}")
    pose = configured[0]
    if not isinstance(pose, Pose3D):
        raise ConfigError("Promotion Queen slots must be Pose3D values")
    return pose


__all__ = [
    "GraveyardSlots",
    "PromotionQueenSlots",
    "square_to_zone",
    "graveyard_slot",
    "promotion_queen_slot",
]
