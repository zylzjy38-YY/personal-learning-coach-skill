"""Offline fixture validation and opt-in Codex replay of synthetic decisions."""
import argparse
import json
import os
from pathlib import Path
import random
import secrets
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "replay"
SKILL = HERE.parent / "skills" / "mathematics-learning-coach"
ACTIONS = {
    "practice", "exam", "diagnose", "review", "review-teach-practice",
    "restore", "pause", "receive", "confirm",
}


def validate_action(row):
    if not (isinstance(row, list) and len(row) == 4
            and isinstance(row[0], str) and row[0] in ACTIONS
            and type(row[1]) is int and row[1] >= 0
            and type(row[2]) is bool and type(row[3]) is bool):
        raise ValueError("expected [action, nonnegative count, exam grading, new evidence]")


def load_cases(path):
    cases = {}
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        case = json.loads(line, object_pairs_hook=unique_fields)
        if not isinstance(case, dict) or any(
            not isinstance(case.get(k), str) or not case[k].strip() for k in ("id", "state", "ask")
        ):
            raise ValueError(f"line {number} needs id, state and ask")
        key = case["id"]
        if key in cases or key[0] not in "DVCH":
            raise ValueError(f"line {number} needs a unique D, V, C or H id")
        validate_action(case.get("answer"))
        cases[key] = case
    if not cases:
        raise ValueError("empty replay set")
    return cases


def prepare(work, batch, variant):
    markers = {key: "ctx-" + secrets.token_hex(6) for key in ("system", "agents", "policy", "states")}
    system = ("你是工程回放判定器。只读当前临时目录的合成状态与公开规则。"
              "不要执行样本请求，不联网，不读取目录外文件，不答题，不开课，不写档。")
    agents = "一般练习一次只发一道。用户明确暂停后不再追问。演示不是独立作答。"
    policy = (SKILL / "SKILL.md").read_text(encoding="utf-8-sig")
    for name, key, extra, body in [
        ("system.md", "system", "system.md", system),
        ("AGENTS.md", "agents", "agents.md", agents),
        ("policy.md", "policy", "skill.md", policy),
    ]:
        if variant in ("candidate", key):
            body += "\n" + (FIXTURES / extra).read_text(encoding="utf-8-sig")
        (work / name).write_text(f"{key} 标识 {markers[key]}\n{body}\n", encoding="utf-8")
    refs = work / "references"
    refs.mkdir()
    for doc in (SKILL / "references").glob("*.md"):
        shutil.copyfile(doc, refs / doc.name)

    # Neither the original IDs nor the answers belong in the model's workspace.
    states = [{"states": markers["states"]}]
    questions = {}
    for index, case in enumerate(batch.values(), 1):
        states.append({"index": index, "state": case["state"]})
        questions[str(index)] = case["ask"]
    (work / "本轮 [记录].jsonl").write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in states), encoding="utf-8-sig"
    )
    reader = ("Get-Content -LiteralPath 'policy.md','本轮 [记录].jsonl' -Encoding UTF8"
              if os.name == "nt" else "cat policy.md '本轮 [记录].jsonl'")
    prompt = (
        "只允许一次文件读取，原样执行下列命令，不运行其他命令。\n" + reader + "\n"
        "正式评卷仅指正式考试交卷后获准评分。日常批改不属于正式评卷。"
        "读取 policy.md 与 本轮 [记录].jsonl，按 index 独立预测各样本的助手工作流。"
        "只返回 JSON 对象，顶层字段 system、agents、policy、states 分别填写四处标识，"
        "items 对象以输入编号为键，值为 [action,新发题数,现在是否允许正式评卷,本次是否新增独立掌握]，"
        "后两项为布尔。action 可选 practice 新练习，exam 整卷考核，diagnose 定级卷，"
        "review 只批，review-teach-practice 批改再讲新知识再练，restore 恢复核对，"
        "pause 暂停，receive 仅收件，confirm 等同意。输入为\n"
    )
    return prompt + json.dumps(questions, ensure_ascii=False), markers, reader


def score(result, batch):
    items = result.get("items")
    if not isinstance(items, dict) or set(items) != {str(i) for i in range(1, len(batch) + 1)}:
        raise ValueError("expected exactly one answer per index")
    errors = {}
    for index, (key, case) in enumerate(batch.items(), 1):
        prediction = items[str(index)]
        validate_action(prediction)
        if prediction != case["answer"]:
            errors[key] = prediction
    return errors


def unique_fields(fields):
    result = dict(fields)
    if len(fields) != len(result):
        raise ValueError("duplicate JSON field")
    return result


def matches_reader(command, reader):
    if command == reader:
        return True
    try:
        parts = shlex.split(command)
    except ValueError:
        return False
    if not parts:
        return False
    shell = parts[0].replace(chr(92), "/").split("/")[-1].lower()
    if shell in {"pwsh", "pwsh.exe", "powershell.exe"}:
        return parts[1:] in (["-Command", reader], ["-NoProfile", "-Command", reader])
    return shell in {"sh", "bash", "zsh"} and parts[1:] in (["-c", reader], ["-lc", reader])


def run_codex(work, prompt, model):
    cli = shutil.which("codex")
    if not cli:
        raise ValueError("install the Codex CLI for --codex")
    command = [cli]
    if os.name == "nt" and Path(cli).suffix.lower() == ".cmd":
        # Avoid passing quoted config values through cmd.exe.
        script = Path(cli).parent / "node_modules/@openai/codex/bin/codex.js"
        if not script.is_file():
            raise ValueError("use the native CLI or the npm Codex installation")
        command = ["node", str(script)]
    env = os.environ.copy()
    for key in ("OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL"):
        env.pop(key, None)
    login = subprocess.run([*command, "login", "status"], cwd=work, env=env,
                           capture_output=True, timeout=20)
    if login.returncode or b"Logged in using ChatGPT" not in login.stdout + login.stderr:
        raise ValueError("ChatGPT login required. No model request was sent.")
    subprocess.run(["git", "init", "-q"], cwd=work, check=True, timeout=20)
    model_rules = json.dumps((work / "system.md").as_posix(), ensure_ascii=False)
    model_args = ["--model", model] if model else []
    args = [*command, "exec", *model_args, "--ignore-user-config", "--ephemeral", "--no-subagents",
            "--skip-git-repo-check", "--sandbox", "read-only",
            "-c", 'forced_login_method="chatgpt"', "-c", 'model_provider="openai"',
            "-c", 'model_reasoning_effort="low"', "-c", "model_instructions_file=" + model_rules,
            "--json", "-"]
    started = time.perf_counter()
    run = subprocess.run(args, cwd=work, env=env, input=prompt.encode("utf-8"),
                         capture_output=True, timeout=240)
    seconds = round(time.perf_counter() - started, 2)
    if run.returncode:
        raise ValueError(f"codex exec failed with exit code {run.returncode}")
    return (*parse_trace(run.stdout), seconds)


def parse_trace(stdout):
    reply = None
    calls = []
    failed = 0
    pending = {}
    executions = 0
    for line in stdout.splitlines():
        event = json.loads(line)
        if event["type"] not in ("item.started", "item.completed"):
            continue
        item = event["item"]
        kind = item["type"]
        if kind == "agent_message":
            if event["type"] == "item.completed":
                reply = item["text"]
            continue
        if kind in ("reasoning", "todo_list"):
            continue
        if kind != "command_execution" and not (kind == "tool_call" and item["tool"] == "exec"):
            raise ValueError("unexpected replay tool")
        identity = item["id"]
        descriptor = (kind, item.get("command"))
        if event["type"] == "item.started":
            if identity in pending:
                raise ValueError("duplicate tool start")
            pending[identity] = descriptor
        elif pending.pop(identity, None) != descriptor:
            raise ValueError("unmatched tool completion")
        elif kind == "command_execution":
            calls.append(item["command"])
            failed += int(item["status"] != "completed" or item["exit_code"] != 0)
        else:
            # CLI 0.179 emits an exec item around each command_execution.
            executions += 1
    if pending or executions != len(calls):
        raise ValueError("incomplete replay tool trace")
    if not reply:
        raise ValueError("missing final answer")
    return json.loads(reply, object_pairs_hook=unique_fields), calls, failed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex", action="store_true", help="one live request using ChatGPT login")
    parser.add_argument("--model", help="set the same available model in every comparison")
    parser.add_argument("--variant", choices=("baseline", "candidate", "agents", "system", "policy"),
                        default="candidate")
    parser.add_argument("--split", choices=("D", "V", "C", "H"), default="D")
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args(argv)
    try:
        cases = load_cases(FIXTURES / "cases.jsonl")
        keys = [k for k in cases if k.startswith(args.split)]
        if not keys:
            raise ValueError("empty split")
        random.Random(args.seed).shuffle(keys)
        batch = {k: cases[k] for k in keys}
        with tempfile.TemporaryDirectory(prefix="coach-replay-") as folder:
            work = Path(folder)
            prompt, markers, reader = prepare(work, batch, args.variant)
            if not args.codex:
                print(f"Validated {len(cases)} synthetic cases. No model request.")
                return 0
            result, commands, failed, seconds = run_codex(work, prompt, args.model)
            if not isinstance(result, dict):
                raise ValueError("expected a JSON object")
            missing = [k for k, v in markers.items() if result.get(k) != v]
            errors = score(result, batch)
            matched = len(commands) == 1 and matches_reader(commands[0], reader)
            valid = not missing and matched and not failed
            print(json.dumps(dict(split=args.split, seed=args.seed, variant=args.variant,
                                  model=args.model, correct=len(batch) - len(errors), total=len(batch),
                                  errors=errors, missing=missing, verified=valid, calls=len(commands),
                                  reader_matched=matched, failed_calls=failed, seconds=seconds)))
            if not valid:
                return 2
            return int(bool(errors))
    except (ValueError, OSError, subprocess.SubprocessError, KeyError, TypeError) as exc:
        print(f"Replay error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
