"""セッションログとダイス履歴の追記専用ライタ。

CLAUDE.md の「一度出力したログファイルは修正しない」に従い、
どちらも追記のみで書き込み、既存内容は書き換えない。
"""

from datetime import datetime
from pathlib import Path

import yaml


class Logger:
    """セッションログを追記専用で書き出す。"""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # ヘッダのみ最初に書く。以後は追記のみ。
        with self.path.open("w", encoding="utf-8") as handle:
            handle.write(f"# セッションログ\n\n開始: {self._now()}\n\n")

    def write(self, speaker: str, text: str):
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(f"## {speaker} ({self._now()})\n\n{text}\n\n")

    @staticmethod
    def _now() -> str:
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class DiceLog:
    """ダイス履歴を YAML 複数ドキュメントとして追記する。"""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # 空ファイルを用意する。以後は追記のみ。
        self.path.touch()

    def append(self, entry: dict):
        stamped = {"時刻": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), **entry}
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write("---\n")
            yaml.safe_dump(stamped, handle, allow_unicode=True, sort_keys=False)
