"""シナリオファイルの読み込みと推奨探索者数の判定。"""

import re
from pathlib import Path

_DEFAULT_PLAYER_COUNT = 1

# 全角数字を半角に変換するための対応表
_ZEN_TO_HAN = str.maketrans("０１２３４５６７８９", "0123456789")


class Scenario:
    """1 本のシナリオを表す。"""

    def __init__(self, path: Path, title: str, text: str, player_count: int):
        self.path = path
        self.title = title
        self.text = text
        self.player_count = player_count


def load(path: str) -> Scenario:
    """シナリオ Markdown を読み込み、タイトルと探索者数を判定して返す。"""
    file_path = Path(path)
    text = file_path.read_text(encoding="utf-8")
    title = _extract_title(text, fallback=file_path.stem)
    player_count = _extract_player_count(text)
    return Scenario(file_path, title, text, player_count)


def _extract_title(text: str, fallback: str) -> str:
    """先頭の見出し (# ...) をタイトルとして使う。"""
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            return stripped.lstrip("#").strip()
    return fallback


def _extract_player_count(text: str) -> int:
    """シナリオ本文から推奨探索者数を読み取る。

    "探索者数: 3人"、"探索者 1 から 2 人"、"探索者1～2人を想定" などに対応する。
    範囲表記の場合は上限を採用する。読み取れない場合は既定値を返す。
    """
    normalized = text.translate(_ZEN_TO_HAN)

    # "探索者数: N人" / "探索者 N 人" / "探索者N～M人" などを探す
    range_pattern = re.compile(
        r"探索者[数\s]*[:：]?\s*(\d+)\s*(?:[~～\-から]\s*(\d+))?\s*人"
    )
    match = range_pattern.search(normalized)
    if match:
        low = int(match.group(1))
        high = int(match.group(2)) if match.group(2) else low
        return max(low, high)

    return _DEFAULT_PLAYER_COUNT
