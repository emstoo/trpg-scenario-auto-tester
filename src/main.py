"""TRPG シナリオ自動進行ツールのエントリポイント。

使い方:
    uv run -m src.main scenarios/サンプルシナリオ.md
    uv run -m src.main scenarios/サンプルシナリオ2.md --players 3 --model sonnet
"""

import argparse
import re
import string
import sys
from datetime import datetime
from pathlib import Path

from . import character
from . import scenario as scenario_module
from .claude_client import ClaudeError
from .orchestrator import Session
from .session_log import DiceLog, Logger

_SYSTEM = "coc7"
_ROOT = Path(__file__).resolve().parent.parent


def _slot_name(index: int) -> str:
    """0 -> player_a, 1 -> player_b ..."""
    return f"player_{string.ascii_lowercase[index]}"


def _safe_name(title: str) -> str:
    """ディレクトリ名に使えるようシナリオ名を整える。"""
    cleaned = re.sub(r"[\\/:*?\"<>|]", "", title).strip()
    return cleaned or "scenario"


def _prepare_characters(scenario, count, model, char_dir, regenerate):
    """探索者を必要数そろえる。既存シートがあれば再利用する。"""
    sheets = {}
    for index in range(count):
        slot = _slot_name(index)
        sheet_path = char_dir / f"{slot}.yaml"
        if sheet_path.exists() and not regenerate:
            print(f"  既存のシートを読み込み: {slot}")
            sheets[slot] = character.load_sheet(sheet_path)
            continue
        print(f"  探索者を生成中: {slot} ...")
        sheet = character.generate(scenario, slot, model)
        character.save_sheet(sheet, char_dir)
        info = sheet["基本情報"]
        print(f"    -> {info['探索者名']} ({info['職業']})")
        sheets[slot] = sheet
    return sheets


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="CoC7 シナリオを GM とプレイヤーの Claude で自動進行する"
    )
    parser.add_argument("scenario", help="シナリオ Markdown ファイルのパス")
    parser.add_argument("--model", default="sonnet", help="使用するモデル (既定: sonnet)")
    parser.add_argument(
        "--players", type=int, default=None, help="探索者数 (省略時はシナリオから判定)"
    )
    parser.add_argument(
        "--max-turns", type=int, default=100, help="最大ターン数 (既定: 100)"
    )
    parser.add_argument(
        "--regenerate", action="store_true", help="既存のキャラクターシートを無視して再生成する"
    )
    args = parser.parse_args(argv)

    scenario_path = Path(args.scenario)
    if not scenario_path.exists():
        print(f"シナリオが見つかりません: {scenario_path}", file=sys.stderr)
        return 1

    scenario = scenario_module.load(scenario_path)
    count = args.players if args.players else scenario.player_count

    safe = _safe_name(scenario.title)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    char_dir = _ROOT / "character_data" / _SYSTEM / safe
    dice_dir = _ROOT / "dice_results" / _SYSTEM / safe
    log_dir = _ROOT / "logs" / _SYSTEM / safe

    print(f"シナリオ: {scenario.title}")
    print(f"探索者数: {count} 名  モデル: {args.model}")
    print("キャラクター準備:")

    try:
        sheets = _prepare_characters(scenario, count, args.model, char_dir, args.regenerate)
    except ClaudeError as exc:
        print(f"キャラクター生成に失敗しました: {exc}", file=sys.stderr)
        return 1

    log_path = log_dir / f"{safe}_{timestamp}.md"
    dice_path = dice_dir / f"{safe}_{timestamp}.yaml"
    logger = Logger(log_path)
    dice_log = DiceLog(dice_path)

    print(f"ログ: {log_path}")
    print("セッションを開始します ...\n")

    session = Session(
        scenario=scenario,
        sheets=sheets,
        logger=logger,
        dice_log=dice_log,
        model=args.model,
        max_turns=args.max_turns,
    )

    try:
        summary = session.run()
    except ClaudeError as exc:
        print(f"\nセッション中にエラーが発生しました: {exc}", file=sys.stderr)
        logger.write("SYSTEM", f"エラーで中断: {exc}")
        return 1
    except KeyboardInterrupt:
        print("\n中断されました。", file=sys.stderr)
        logger.write("SYSTEM", "ユーザーにより中断されました。")
        return 130

    # 変化したキャラクターシートを保存する (シートはログではないため更新可)
    for sheet in sheets.values():
        character.save_sheet(sheet, char_dir)

    print("\nセッションが終了しました。")
    print("=" * 60)
    print(summary)
    print("=" * 60)
    print(f"ログ: {log_path}")
    print(f"ダイス履歴: {dice_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
