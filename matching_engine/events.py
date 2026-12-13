from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterator


class JsonlEventLog:
    """Append-only JSONL event log.

    Every order lifecycle event and every trade is one line with a
    monotonic ``seq`` so a log can be replayed to rebuild state exactly.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)

    def append(self, event: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, sort_keys=True) + "\n")

    def read(self) -> Iterator[dict[str, Any]]:
        if not self.path.exists():
            return
        with self.path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if line:
                    yield json.loads(line)

    def events(self) -> list[dict[str, Any]]:
        return list(self.read())
