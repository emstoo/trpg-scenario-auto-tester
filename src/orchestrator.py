"""単一プロセスの進行ループ。

1 つのループが全エージェントの発言順を決定論的に制御し、
同時発言を構造的に起こさない。
"""

from . import character
from . import dice
from . import prompts
from .claude_client import call, call_json, ClaudeError


class Session:
    """1 本のセッションの状態と進行を保持する。"""

    def __init__(self, scenario, sheets, logger, dice_log, model, max_turns):
        self.scenario = scenario
        self.sheets = sheets  # {player_slot: sheet}
        self.logger = logger
        self.dice_log = dice_log
        self.model = model
        self.max_turns = max_turns
        self.transcript = []  # [(speaker, text)]

    # ロギング補助

    def _record(self, speaker: str, text: str):
        self.transcript.append((speaker, text))
        self.logger.write(speaker, text)

    # 文脈の組み立て (毎ターン全文脈を渡してドリフトを防ぐ)

    def _sheets_digest(self) -> str:
        lines = []
        for slot, sheet in self.sheets.items():
            info = sheet["基本情報"]
            derived = sheet["派生値"]
            skills = ", ".join(
                f"{name} {value}" for name, value in list(sheet["技能"].items())
            )
            lines.append(
                f"[{slot}] {info['探索者名']} ({info['職業']}, {info['年齢']}歳, {info['性別']})\n"
                f"  HP {derived['HP']['現在']}/{derived['HP']['最大']}  "
                f"SAN {derived['SAN']['現在']}/{derived['SAN']['最大']}  "
                f"MP {derived['MP']['現在']}/{derived['MP']['最大']}  "
                f"アイデア {derived['アイデア']}  幸運 {derived['幸運']}\n"
                f"  技能: {skills}"
            )
        return "\n".join(lines)

    def _transcript_text(self) -> str:
        if not self.transcript:
            return "(まだ発言はありません)"
        return "\n".join(f"{speaker}: {text}" for speaker, text in self.transcript)

    def _base_context(self) -> str:
        return (
            f"# シナリオ全文\n{self.scenario.text}\n\n"
            f"# 探索者一覧 (正本となる数値)\n{self._sheets_digest()}\n\n"
            f"# これまでの進行 (全文)\n{self._transcript_text()}\n"
        )

    # GM ターン

    def _gm_turn(self, instruction: str) -> dict:
        prompt = (
            f"{self._base_context()}\n\n# あなたへの指示\n{instruction}\n"
            f"{prompts.GM_JSON_FORMAT}"
        )
        result = call_json(prompt, prompts.GM_SYSTEM, model=self.model)
        return result

    # プレイヤーターン

    def _player_turn(self, slot: str) -> str:
        sheet = self.sheets[slot]
        info = sheet["基本情報"]
        own_sheet = (
            f"あなたの探索者: {info['探索者名']} ({info['職業']})\n"
            f"年齢 {info['年齢']}  性別 {info['性別']}  出身 {info['出身']}\n"
            f"HP {sheet['派生値']['HP']['現在']}/{sheet['派生値']['HP']['最大']}  "
            f"SAN {sheet['派生値']['SAN']['現在']}/{sheet['派生値']['SAN']['最大']}\n"
            f"背景: {sheet.get('背景', {})}"
        )
        prompt = (
            f"# シナリオの導入と公開情報\n{self.scenario.text[:600]}\n\n"
            f"# {own_sheet}\n\n"
            f"# これまでの進行 (全文)\n{self._transcript_text()}\n\n"
            f"# あなたへの指示\n"
            f"あなたは {info['探索者名']} です。直前までの状況を踏まえ、"
            f"あなたの探索者として次に取る行動を 1 つ、地の文とセリフで宣言してください。"
        )
        return call(prompt, prompts.PLAYER_SYSTEM, model=self.model)

    # ダイス判定の解決

    def _resolve_roll(self, roll_request: dict):
        slot = roll_request.get("player")
        skill = roll_request.get("skill", "")
        reason = roll_request.get("reason", "")
        is_san = bool(roll_request.get("is_san_check"))

        if slot not in self.sheets:
            # 対象が曖昧なときは最初の探索者で判定する
            slot = next(iter(self.sheets))
        sheet = self.sheets[slot]
        actor = sheet["基本情報"]["探索者名"]

        if is_san:
            current = sheet["派生値"]["SAN"]["現在"]
            success_loss = roll_request.get("san_success_loss") or "0"
            fail_loss = roll_request.get("san_fail_loss") or "1"
            outcome = dice.san_check(current, success_loss, fail_loss)
            change = character.apply_san_loss(sheet, outcome["loss"])
            entry = {
                "種別": "SAN チェック",
                "探索者": actor,
                "理由": reason,
                "出目": outcome["roll"],
                "目標": outcome["target"],
                "結果": "成功" if outcome["success"] else "失敗",
                "喪失": outcome["loss"],
                "SAN 変化": f"{change['前']} -> {change['後']}",
            }
            self.dice_log.append(entry)
            summary = (
                f"[{actor}] SAN チェック ({reason}): "
                f"1d100={outcome['roll']} / SAN {outcome['target']} "
                f"=> {'成功' if outcome['success'] else '失敗'}, "
                f"SAN を {outcome['loss']} 喪失 ({change['前']} -> {change['後']})"
            )
            self._record("DICE", summary)
            return summary

        target = character.lookup_skill_value(sheet, skill)
        outcome = dice.skill_check(target)
        entry = {
            "種別": "技能判定",
            "探索者": actor,
            "技能": skill,
            "理由": reason,
            "出目": outcome["roll"],
            "目標": outcome["target"],
            "結果": outcome["level"],
        }
        self.dice_log.append(entry)
        summary = (
            f"[{actor}] {skill} 判定 ({reason}): "
            f"1d100={outcome['roll']} / 目標 {outcome['target']} => {outcome['level']}"
        )
        self._record("DICE", summary)
        return summary

    # 進行本体

    def run(self) -> str:
        self.logger.write(
            "SYSTEM",
            f"シナリオ「{self.scenario.title}」のセッションを開始します "
            f"(探索者 {len(self.sheets)} 名)。",
        )

        # 導入: GM がシナリオの導入を描写する
        opening = self._gm_turn(
            "セッションの導入です。シナリオの導入部に沿って最初の場面を簡潔に描写し、"
            "探索者が次にどうするかを問いかけて止まってください。"
            "探索者の行動や内心は書かず、プレイヤーの宣言を待ちます。まだ判定は不要です。"
        )
        self._record("GM", opening.get("narration", ""))
        ended = self._handle_gm_output(opening)

        turn = 0
        stall_guard = _StallGuard()
        while not ended and turn < self.max_turns:
            turn += 1

            # 各プレイヤーが順番に行動を宣言する
            for slot in self.sheets:
                action = self._player_turn(slot)
                self._record(slot.upper(), action)

            # GM が応答し、必要なら判定を要求する
            response = self._gm_turn(
                "各探索者の宣言した行動に対し、その結果として起きたこと "
                "(情景や NPC の反応) だけを簡潔に描写してください。"
                "探索者の行動や内心を勝手に付け足さず、描写したら次の行動を問いかけて止まります。"
                "判定が必要なら roll_request で 1 件だけ要求してください。"
            )
            self._record("GM", response.get("narration", ""))
            ended = self._handle_gm_output(response)

            if stall_guard.is_stalled(response.get("narration", "")):
                self.logger.write("SYSTEM", "進行が停滞したと判断し、セッションを終了します。")
                ended = True

        if turn >= self.max_turns and not ended:
            self.logger.write("SYSTEM", "最大ターン数に達したためセッションを終了します。")

        return self._finish()

    def _handle_gm_output(self, gm_output: dict) -> bool:
        """GM 出力中の判定要求を解決し、終了フラグを返す。"""
        ended = bool(gm_output.get("scene_ended"))
        roll_request = gm_output.get("roll_request")

        # 1 ターン内で連鎖する判定要求を上限付きで処理する
        guard = 0
        while roll_request and guard < 5:
            guard += 1
            self._resolve_roll(roll_request)
            follow = self._gm_turn(
                "直前のダイス結果を、情景や NPC の反応として簡潔に反映してください。"
                "結果 (エクストリーム成功 / ハード成功 / 通常成功 / 失敗 / ファンブル) に応じて描写を分岐させます。"
                "探索者の行動や内心は代弁せず、反映したら次の行動を問いかけて止まります。"
                "続けて別の判定が必要なら roll_request で要求してください。"
            )
            self._record("GM", follow.get("narration", ""))
            ended = ended or bool(follow.get("scene_ended"))
            roll_request = follow.get("roll_request")
        return ended

    def _finish(self) -> str:
        """セッションの要約を生成して返す。"""
        prompt = (
            f"{self._base_context()}\n\n# あなたへの指示\n"
            "このセッションの要約を書いてください。物語の流れ、各探索者の結末、"
            "最終的な HP と SAN の状態、到達したエンディングに触れてください。"
            "JSON ではなく、通常の文章で書いてください。"
        )
        try:
            summary = call(prompt, prompts.GM_SYSTEM, model=self.model)
        except ClaudeError as exc:
            summary = f"(要約の生成に失敗しました: {exc})"
        self.logger.write("SUMMARY", summary)
        return summary


class _StallGuard:
    """同じ描写の繰り返しによる停滞を検出する。"""

    def __init__(self, threshold: int = 3):
        self.threshold = threshold
        self.last = None
        self.repeat = 0

    def is_stalled(self, narration: str) -> bool:
        key = (narration or "").strip()[:80]
        if key and key == self.last:
            self.repeat += 1
        else:
            self.repeat = 0
            self.last = key
        return self.repeat >= self.threshold
