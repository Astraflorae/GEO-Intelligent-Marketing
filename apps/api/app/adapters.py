"""Back-compat export of the V7 adapter catalog."""

from app.monitor.adapters import SearchAdapter, build_adapter, describe_platforms
from app.monitor.catalog import PLATFORMS, platform_ids as platform_names

__all__ = ["PLATFORMS", "SearchAdapter", "build_adapter", "describe_platforms", "platform_names"]
