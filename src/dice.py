"""ダイスロールと CoC7 の成功判定。

ダイスはシステム側で振り、Claude には数値結果を作らせない。
成功度はクトゥルフ神話 TRPG 第 7 版に従う (失敗 / 通常 / ハード / エクストリーム)。
"""

import random
import re

_DICE_PATTERN = re.compile(r"^\s*(\d+)\s*[dD]\s*(\d+)\s*(?:([+\-])\s*(\d+))?\s*$")


def roll(notation: str) -> int:
    """3d6, 2d6+6, 1d100, 1d6 のようなダイス式を振って合計を返す。

    数値のみ ("0", "3") が渡された場合はその値を返す。
    """
    text = str(notation).strip()
    if text.lstrip("+-").isdigit():
        return int(text)
    match = _DICE_PATTERN.match(text)
    if not match:
        raise ValueError(f"ダイス式として解釈できません: {notation}")
    count = int(match.group(1))
    sides = int(match.group(2))
    if count < 1 or sides < 1:
        raise ValueError(f"ダイス式の値が不正です: {notation}")
    total = sum(random.randint(1, sides) for _ in range(count))
    if match.group(3):
        modifier = int(match.group(4))
        total += modifier if match.group(3) == "+" else -modifier
    return total


def skill_check(skill_value: int) -> dict:
    """1d100 を振り、技能値に対する成功度を判定する (CoC7)。

    返り値: roll, target, level, success のキーを持つ辞書。
    level は エクストリーム成功 / ハード成功 / 通常成功 / 失敗 / ファンブル
    のいずれか。第 7 版にはクリティカル段階は存在しない。
    """
    value = max(0, int(skill_value))
    die = random.randint(1, 100)
    if die <= value // 5:
        level = "エクストリーム成功"
    elif die <= value // 2:
        level = "ハード成功"
    elif die <= value:
        level = "通常成功"
    elif _is_fumble(die, value):
        level = "ファンブル"
    else:
        level = "失敗"
    success = level in ("エクストリーム成功", "ハード成功", "通常成功")
    return {"roll": die, "target": value, "level": level, "success": success}


def _is_fumble(die: int, skill_value: int) -> bool:
    """ファンブル判定。技能値 50 未満は 96-100、50 以上は 100 のみ。"""
    if skill_value < 50:
        return die >= 96
    return die == 100


def san_check(current_san: int, success_loss: str, fail_loss: str) -> dict:
    """SAN チェック。1d100 が現在 SAN 以下なら成功。

    成功 / 失敗それぞれの喪失値 (例: "0", "1", "1d3", "1d6") を振って
    実際の喪失量を決める。
    """
    san = max(0, int(current_san))
    die = random.randint(1, 100)
    success = die <= san
    loss_notation = success_loss if success else fail_loss
    loss = roll(loss_notation) if loss_notation not in (None, "") else 0
    loss = max(0, loss)
    return {
        "roll": die,
        "target": san,
        "success": success,
        "loss": loss,
        "loss_notation": loss_notation,
    }
