"""Claude ヘッドレス実行のラッパー。

`claude -p` を 1 回呼び出して 1 応答を取得する。
`--json-schema` は現行 CLI で空応答になるため使わず、
構造化出力はプロンプトで JSON を指示し result から自前で抽出する。
"""

import json
import subprocess


class ClaudeError(RuntimeError):
    """Claude 呼び出しが失敗したことを表す。"""


def call(
    prompt: str,
    system_prompt: str,
    model: str = "sonnet",
    timeout: int = 300,
) -> str:
    """Claude を 1 回呼び出し、応答テキストを返す。

    --output-format json の result フィールドを取り出す。
    """
    cmd = [
        "claude",
        "-p",
        prompt,
        "--system-prompt",
        system_prompt,
        "--model",
        model,
        "--output-format",
        "json",
    ]
    try:
        completed = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise ClaudeError(f"Claude 呼び出しがタイムアウトしました ({timeout} 秒)") from exc

    if completed.returncode != 0:
        raise ClaudeError(
            f"Claude が異常終了しました (code={completed.returncode}): {completed.stderr.strip()}"
        )

    raw = completed.stdout.strip()
    if not raw:
        raise ClaudeError("Claude から空の応答が返りました")

    try:
        envelope = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ClaudeError(f"Claude の応答 JSON を解釈できません: {raw[:200]}") from exc

    if envelope.get("is_error"):
        raise ClaudeError(f"Claude がエラーを返しました: {envelope.get('result')}")

    result = envelope.get("result")
    if not isinstance(result, str) or not result.strip():
        raise ClaudeError("Claude の result が空です")
    return result.strip()


def call_json(
    prompt: str,
    system_prompt: str,
    model: str = "sonnet",
    timeout: int = 300,
    retries: int = 2,
) -> dict:
    """JSON オブジェクトを返すことを期待して Claude を呼び出す。

    応答テキストから最初の JSON オブジェクトを抽出して返す。
    抽出に失敗した場合は retries 回まで再試行する。
    """
    last_error = None
    for attempt in range(retries + 1):
        text = call(prompt, system_prompt, model=model, timeout=timeout)
        obj = extract_json_object(text)
        if obj is not None:
            return obj
        last_error = text
    raise ClaudeError(f"JSON オブジェクトを抽出できませんでした: {last_error[:300] if last_error else ''}")


def extract_json_object(text: str):
    """テキスト中の最初の JSON オブジェクトを括弧の対応を見て抽出する。

    コードフェンスや前後の地の文が混ざっていても取り出せる。
    """
    start = text.find("{")
    if start == -1:
        return None
    depth = 0
    in_string = False
    escape = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                candidate = text[start : index + 1]
                try:
                    return json.loads(candidate)
                except json.JSONDecodeError:
                    return None
    return None
