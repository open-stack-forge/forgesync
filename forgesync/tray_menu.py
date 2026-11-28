from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class TrayNode:
    kind: str
    text: str = ""
    id: str = ""
    enabled: bool = True
    children: list[TrayNode] = field(default_factory=list)


def tray_menu_spec(
    status: str,
    paused: bool,
    recent: list[str],
    accounts: list[tuple[str, str]],
) -> list[TrayNode]:
    """Describe the tray menu without depending on Qt."""

    recent_nodes = [
        TrayNode("action", text=line, id=f"recent-{index}", enabled=False)
        for index, line in enumerate(recent[:6])
    ]
    if not recent_nodes:
        recent_nodes = [TrayNode("action", text="No activity yet", id="recent-empty", enabled=False)]
    folder_children = [
        TrayNode("action", text=name, id=f"open:{account_id}") for account_id, name in accounts
    ]
    if not folder_children:
        folder_children = [TrayNode("action", text="No local folder yet", id="open-empty", enabled=False)]
    return [
        TrayNode("action", text=status, id="status", enabled=False),
        TrayNode("separator", id="sep-status"),
        TrayNode("menu", text="Recent activity", id="recent", children=recent_nodes),
        TrayNode("separator", id="sep-recent"),
        TrayNode("action", text="Resume syncing" if paused else "Pause syncing", id="pause"),
        TrayNode("menu", text="Open local folder", id="open", children=folder_children),
        TrayNode("action", text="Show ForgeSync", id="show"),
        TrayNode("separator", id="sep-quit"),
        TrayNode("action", text="Quit", id="quit"),
    ]
