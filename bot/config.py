from __future__ import annotations
import yaml
from dataclasses import dataclass, field


@dataclass
class Config:
    guild_id: int
    admin_user_ids: list[int]
    channels: dict  # non-clan channels: world_decs, graveyard, umpire, resolution, etc.
    diplo_category_ids: list[
        int
    ]  # Discord category IDs holding establish-relations channels
    umpire_assist: dict = field(
        default_factory=dict
    )  # enabled, role_id, model, context_messages


def load_config(path: str = "config.yaml") -> Config:
    with open(path, "r") as f:
        data = yaml.safe_load(f)
    return Config(
        guild_id=data["guild_id"],
        admin_user_ids=data.get("admins", {}).get("user_ids", []),
        channels=data.get("channels") or {},
        diplo_category_ids=data.get("diplo_category_ids") or [],
        umpire_assist=data.get("umpire_assist") or {},
    )
