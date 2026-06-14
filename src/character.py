"""探索者の生成、キャラクターシートの管理 (YAML)。

能力値とダイス判定に使う数値はシステム側が正本として保持し、Claude には
創作部分のみ作らせる。これによりセッション中の数値や設定のぶれを防ぐ。
ルールはクトゥルフ神話 TRPG 第 7 版 (CoC7) に従う。
"""

import re
from pathlib import Path

import yaml

from . import dice
from . import prompts
from .claude_client import call_json

# 能力値のダイス式 (CoC7)。出目に x5 してパーセンタイル表記にする
_ABILITY_FORMULAS = {
    "STR": "3d6",
    "CON": "3d6",
    "POW": "3d6",
    "DEX": "3d6",
    "APP": "3d6",
    "SIZ": "2d6+6",
    "INT": "2d6+6",
    "EDU": "2d6+6",
}

# 能力値は 3d6 / 2d6+6 のままだと 3-18。CoC7 はパーセンタイル表記 (x5) で扱う。
_ABILITY_MULTIPLIER = 5


def _damage_bonus(str_plus_siz: int) -> str:
    """STR + SIZ (パーセンタイル値の合計) からダメージボーナスを求める (CoC7)。"""
    total = str_plus_siz
    if total <= 64:
        return "-2"
    if total <= 84:
        return "-1"
    if total <= 124:
        return "なし"
    if total <= 164:
        return "+1d4"
    if total <= 204:
        return "+1d6"
    if total <= 284:
        return "+2d6"
    if total <= 364:
        return "+3d6"
    return "+4d6"


def roll_abilities() -> dict:
    """8 種の能力値をダイスで決め、パーセンタイル表記 (x5) で返す。"""
    return {
        name: dice.roll(formula) * _ABILITY_MULTIPLIER
        for name, formula in _ABILITY_FORMULAS.items()
    }


def compute_derived(abilities: dict) -> dict:
    """能力値から派生値を計算する (CoC7)。

    能力値はパーセンタイル表記 (3d6 などの出目に x5 した値) で渡される。
    HP は (CON + SIZ) / 10、MP は POW / 5、いずれも端数切り捨て。
    SAN 初期値は POW と同値。
    """
    hp = (abilities["CON"] + abilities["SIZ"]) // 10
    mp = abilities["POW"] // 5
    san = abilities["POW"]
    luck = dice.roll("3d6") * _ABILITY_MULTIPLIER
    idea = abilities["INT"]
    knowledge = abilities["EDU"]
    return {
        "HP": {"最大": hp, "現在": hp},
        "MP": {"最大": mp, "現在": mp},
        "SAN": {"最大": san, "現在": san},
        "幸運": luck,
        "アイデア": idea,
        "知識": knowledge,
        "ダメージボーナス": _damage_bonus(abilities["STR"] + abilities["SIZ"]),
    }


def generate(scenario, player_slot: str, model: str) -> dict:
    """探索者を 1 人生成し、キャラクターシート辞書を返す。

    能力値と派生値はシステムが決め、創作部分のみ Claude に生成させる。
    """
    abilities = roll_abilities()
    derived = compute_derived(abilities)
    recommended = _extract_recommended_skills(scenario.text)
    summary = _scenario_summary(scenario.text)

    prompt = prompts.character_gen_prompt(
        scenario.title, summary, abilities, derived, recommended, player_slot
    )
    creative = call_json(prompt, prompts.CHARACTER_GEN_SYSTEM, model=model)

    skills = creative.get("技能", {})
    if not isinstance(skills, dict):
        skills = {}
    skills = {str(name): _clamp_skill(value) for name, value in skills.items()}

    # 推奨技能が抜けていたら初期値で補う
    for skill_name in recommended:
        if skill_name not in skills:
            skills[skill_name] = 30
    # 母国語を EDU と同値で補う
    skills.setdefault("母国語", abilities["EDU"])

    sheet = {
        "基本情報": {
            "探索者名": creative.get("探索者名", "名無しの探索者"),
            "プレイヤー": player_slot,
            "職業": creative.get("職業", "無職"),
            "年齢": creative.get("年齢", 25),
            "性別": creative.get("性別", "不明"),
            "出身": creative.get("出身", "不明"),
        },
        "能力値": abilities,
        "派生値": derived,
        "技能": skills,
        "所持品": creative.get("所持品", []),
        "背景": creative.get("背景", {}),
        "記録": [],
    }
    return sheet


def _clamp_skill(value) -> int:
    """技能値を 1 から 99 に収める。"""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return 30
    return max(1, min(99, number))


def _extract_recommended_skills(text: str) -> list:
    """シナリオ概要から推奨技能 / 準推奨技能を抽出する。"""
    skills = []
    for line in text.splitlines():
        if "推奨技能" in line:
            # 〈...〉で囲まれた技能名を拾う
            skills.extend(re.findall(r"[〈《](.+?)[〉》]", line))
    # 重複を除きつつ順序を保つ
    seen = []
    for skill in skills:
        cleaned = skill.strip()
        if cleaned and cleaned not in seen:
            seen.append(cleaned)
    return seen


def _scenario_summary(text: str, max_chars: int = 1200) -> str:
    """シナリオ冒頭の概要 / あらすじ部分を要約用に切り出す。"""
    return text[:max_chars]


def lookup_skill_value(sheet: dict, skill_name: str) -> int:
    """技能名から判定の目標値を引く。

    技能、アイデア、幸運、知識、回避 (DEX / 2)、SAN にも対応する。
    技能名の表記ゆれ (括弧やパーセント) を吸収する。
    """
    normalized = _normalize_skill(skill_name)

    if normalized in ("san", "サンチェック", "正気度", "san値"):
        return sheet["派生値"]["SAN"]["現在"]
    if normalized in ("アイデア", "idea"):
        return sheet["派生値"]["アイデア"]
    if normalized in ("幸運", "luck", "ラック"):
        return sheet["派生値"]["幸運"]
    if normalized in ("知識", "know"):
        return sheet["派生値"]["知識"]
    if normalized in ("回避", "dodge"):
        return sheet["能力値"]["DEX"] // 2

    # 技能辞書から表記ゆれを吸収して照合
    for name, value in sheet["技能"].items():
        if _normalize_skill(name) == normalized:
            return int(value)

    # 能力値そのものを技能名として指定された場合
    if skill_name.upper() in sheet["能力値"]:
        return sheet["能力値"][skill_name.upper()]

    # 見つからない場合は控えめな既定値
    return 25


def _normalize_skill(name: str) -> str:
    """技能名から括弧 / パーセント / 空白を除いて比較しやすくする。"""
    text = str(name)
    text = re.sub(r"[（(].*?[）)]", "", text)
    text = re.sub(r"\d+%?", "", text)
    text = text.replace("〈", "").replace("〉", "").replace("《", "").replace("》", "")
    return text.strip().lower()


def apply_san_loss(sheet: dict, loss: int) -> dict:
    """SAN を減らし、変化を記録する。返り値は変化情報。"""
    before = sheet["派生値"]["SAN"]["現在"]
    after = max(0, before - loss)
    sheet["派生値"]["SAN"]["現在"] = after
    record = {"種別": "SAN 変化", "前": before, "後": after, "差分": -(before - after)}
    sheet["記録"].append(record)
    return record


# キャラクターシートの保存 / 読み込み


def save_sheet(sheet: dict, directory: Path) -> Path:
    """キャラクターシートを YAML で保存する。"""
    directory.mkdir(parents=True, exist_ok=True)
    slot = sheet["基本情報"]["プレイヤー"]
    path = directory / f"{slot}.yaml"
    with path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(sheet, handle, allow_unicode=True, sort_keys=False)
    return path


def load_sheet(path: Path) -> dict:
    """YAML からキャラクターシートを読み込む。"""
    with Path(path).open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)
