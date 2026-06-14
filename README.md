# TRPG シナリオ自動テスター

Claude を GM 役とプレイヤー役の複数エージェントとして動かし、CoC7 (クトゥルフ神話 TRPG 第 7 版) のシナリオを人手を介さず最後まで自動進行させ、その全文をログとして残す検証ツール。
設計の意図と背景は `docs/project-intent.md` を参照のこと。

## 使い方

```
uv run -m src.main scenarios/sample_1.md
uv run -m src.main scenarios/sample_2.md --players 3 --model sonnet
uv run -m src.main scenarios/sample_1.md --max-turns 50
```

オプション:

- `--model` 使用するモデル (既定: sonnet)
- `--players` 探索者数 (省略時はシナリオ冒頭の記述から判定)
- `--max-turns` 最大ターン数 (既定: 100)
- `--regenerate` 既存のキャラクターシートを無視して再生成する

## 動作

1. シナリオ Markdown を読み、推奨探索者数を判定する
2. 不足する探索者を自動生成する。能力値と派生値 (HP, MP, SAN など) はシステムが正本として決め、名前 / 職業 / 技能配分 / 背景は Claude が生成する
3. 単一プロセスの進行ループが GM とプレイヤーの発言順を決定論的に制御する
4. GM の判定要求は構造化出力で受け取り、ダイスはシステム側で振る
5. SAN 変化はシステムがキャラクターシートへ反映し、前後を記録する
6. 結末到達 / 最大ターン / 停滞検出のいずれかで終了し、要約を出力する

## 出力先

- `logs/{system}/{scenario}/` セッションログ (追記専用、後から書き換えない)
- `dice_results/{system}/{scenario}/` ダイス履歴 (YAML)
- `character_data/{system}/{scenario}/` キャラクターシート (YAML、セッション中の変化を反映)

## ソース構成

- `src/main.py` エントリポイント (CLI)
- `src/orchestrator.py` 進行ループ
- `src/claude_client.py` `claude -p` のラッパーと構造化出力の抽出
- `src/dice.py` ダイスと CoC7 の成功判定 / SAN チェック
- `src/character.py` 探索者生成とキャラクターシート管理
- `src/scenario.py` シナリオ読み込みと探索者数判定
- `src/session_log.py` ログとダイス履歴の追記専用ライタ
- `src/prompts.py` 各エージェントのシステムプロンプト

補足: 構造化出力は現行 CLI の `--json-schema` が空応答になるため使わず、プロンプトで JSON を指示し応答から抽出する方式にしている。
CoC7 のルール (能力値のダイス式、HP や SAN などの派生値の計算、成功判定やファンブルの基準) は `src/dice.py` と `src/character.py` に実装済みである。
`scenarios/` の 2 本は本リポジトリ用に新規作成したオリジナルシナリオである。

---

# 引き継ぎ一式 (carryover)

旧プロジェクトをアーカイブするにあたり、新しいプロジェクトへ引き継ぐべきものだけをまとめたもの。
このフォルダの中身を新ディレクトリへ移せば、旧実装のコードに依存せず再構築を始められる。

## 含めたもの

### docs/project-intent.md

再構築のための仕様書。
このプロジェクトで実現したかったこと、旧実装が破綻した原因、Claude の呼び出しに関する検証結果、推奨アーキテクチャ、合格条件をまとめている。
新プロジェクトでは、まずこれを読むところから始める。

### scenarios/

実際に遊ぶための CoC7 シナリオ。

- sample_1.md (探索者 1 人)
- sample_2.md (探索者 3 人)

### systems/coc7/

クトゥルフ神話 TRPG 第 7 版の参照資料。

- system_rules.md (判定、能力値、SAN、戦闘、成長などのルール)
- character_sheet_template.md (キャラクターシートの項目定義)

補足: system_rules.md の HP 計算は (CON + SIZ) / 10 である。
旧実装のコードは (CON + SIZ) / 2 で計算しており誤っていた。再構築ではこの参照資料を正とする。

### CLAUDE.md

開発ルールと記法ルール (日本語と英語の間に半角スペース、半角括弧、絵文字と強調記法の禁止など)。
新プロジェクトでも踏襲する。

## あえて含めなかったもの (アーカイブ側に残す)

- src/ の Python 実装一式: 破綻したアーキテクチャ本体。再構築では作り直す
- tmux_manager.sh: 多重プロセス構成。project-intent.md の推奨に従い廃止する
- roles/: 旧設計に密結合した役割指示書。役割の意図は project-intent.md に蒸留済み
- prompts/: 旧プロンプト断片
- logs/: 旧セッションログ。破綻の証跡は project-intent.md の 11 章に記録済み
- character_data/, dice_results/, turn_states/: 旧セッションの状態ファイル
- pyproject.toml, uv.lock, .venv/, .env, .python-version: 再生成できる環境設定。.env の値は破綻時の調整値なので引き継がない
- README.md, docs/ の旧文書: 破綻したシステムの説明
