"""Resource limits for repository inspection."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ScanConfig:
    max_file_bytes: int = 1_000_000
    max_entries: int = 20_000
    excluded_dirs: frozenset[str] = frozenset(
        {".git", ".venv", "venv", "node_modules", "__pycache__", "build", "dist"}
    )
    max_directory_entries: int = 20_000

    def __post_init__(self) -> None:
        if self.max_file_bytes <= 0 or self.max_entries <= 0 or self.max_directory_entries <= 0:
            raise ValueError("Scan limits must be positive")
