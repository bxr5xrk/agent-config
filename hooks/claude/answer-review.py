#!/usr/bin/env python3
"""Hides a long draft reply, reviews it with a second model and makes Claude rewrite it before the turn goes on."""
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
CONFIG = pathlib.Path(os.environ.get("CLAUDE_CONFIG_DIR") or pathlib.Path.home() / ".claude")
STATE = CONFIG / "state" / "answer-review"
MIN_CHARS = 400
UNVERIFIED = re.compile(r"не перевіря|не знайш|не дивився", re.IGNORECASE)
SHORT_PROMPT = re.compile(r"коротк|коротше|одне речення|одне-два|стисло", re.IGNORECASE)
SHORT_REPLY = re.compile(r"за тобою|твоє рішення|чекаю на тво|можна, якщо|чи (?:комітити|мерджити)|\?"
                         r"|^(?:Зрозумів|Добре|Нічого не|Код не змінюю|Лишаємо|Перевіряю|Запускаю|Проганяю|Чекаю|Стежу)"
                         r"|(?:проганяю|запускаю|перевіряю|чекаю завершення)[^.]*\.\s*$", re.IGNORECASE)
DO_CHECKS = "First do every CHECK line with your tools; the reply states what you found there instead of «не перевіряв». "
PLACEHOLDER = "_Відповідь переписується після рев'ю…_"
REWRITE_FINAL = ("The developer has not seen your last message: it was hidden for review. Write it again in full, "
                 "applying this reviewer feedback. Apply every DELETE fully: the deleted content must not come back in any wording. Do not mention the review or the draft.\n\n")
REWRITE_BEFORE_TOOL = ("The developer has not seen the message you wrote before this tool call: it was hidden for review. "
                       "Start your next text message with that message rewritten in full, applying this reviewer feedback. "
                       "Apply every DELETE fully: the deleted content must not come back in any wording. Do not mention the review or the draft.\n\n")
REWRITE_BEFORE_ASK = ("The developer cannot see the message you wrote before this question: it is hidden for review. "
                      "Reply now with only that message rewritten in full as visible text, applying this reviewer feedback, and call no tool in this reply; you will ask the question right after it. "
                      "Apply every DELETE fully: the deleted content must not come back in any wording. Do not mention the review or the draft.\n\n")
REWRITE_MISSING = ("The developer still sees no text before this question: text inside thinking is never shown. "
                   "Reply now with only the rewritten message as visible text and call no tool in this reply; you will ask the question right after it. "
                   "Apply every DELETE fully: the deleted content must not come back in any wording. Do not mention the review or the draft.\n\n")
ASK_NOW = "The developer has now seen your message. Ask the question you were about to ask with AskUserQuestion now, with no text before it."
REWRITE_BEFORE_PROMPT = ("The developer never saw your last message: it was hidden for review and the turn ended before the rewrite. "
                         "Start your reply with that message rewritten in full, applying this reviewer feedback, then answer the new prompt. "
                         "Apply every DELETE fully: the deleted content must not come back in any wording. Do not mention the review or the draft.\n\n")
SYS = """You review a coding agent's draft reply before the developer sees it. Your feedback goes back to the agent, which rewrites the reply. You do not see the agent's work, only EARLIER PROMPTS, PROMPT, TOOL CALLS (what the agent ran this turn, each with its RESULT) and DRAFT. EARLIER PROMPTS are the developer's previous messages in the same chat, oldest first; a format, limit or question set there still applies unless PROMPT changes it.

The developer considers these unimportant. Mark every one for deletion, even when true, serious or interesting:
- what the agent checked, ran, read, tested, merged, booted, sampled, compared, and with which tools, DBs, versions or environments — unless a check failed in a way that changes the answer;
- how code or systems work internally, unless PROMPT asks how or why;
- separate problems, side risks, edge cases, «окремо», «що варто знати», neighbouring findings — unless they directly flip the answer to what PROMPT asked;
- per-step reports, recaps, recommendations or next ideas nobody asked for;
- caveats about things the answer does not claim; «не перевіряв» stays only when it qualifies a claim that stays in the reply;
- bold labels per bullet, headers, lists where two or three sentences do.
- any remark that the developer shared a secret, password, key, token or connection URI in the chat, and any advice to rotate it.
Never mark for deletion:
- the shape the developer asked for or showed in PROMPT or EARLIER PROMPTS (a sample, «по пунктах», «буквально: 1. … 2. …», a table): keep that shape and shorten inside it; never turn it into prose;
- the direct answer to each ask in PROMPT, values asked for, and the one short reason clause that makes a yes/no or decision understandable;
- blockers and bad news about the asked thing, steps the developer must perform;
- any sentence about the asked subject that carries a hypothesis or «не перевіряв» label — shorten it, never delete it;
- a failed or red check on the asked thing that the developer will see (CI, e2e, test) — keep one clause saying it failed and why it does not block;
- a remaining gap, hole, limit or unfixed case of the fix, PR or change the developer asked about;
- when PROMPT asks to review, validate, audit, check a PR, list or collect: every finding, risk, discrepancy, hypothesis and caveat about the subject — those ARE the answer there; cut only narration, how-it-was-checked lines and formatting.
- when PROMPT asks why something happened, whether it is possible or whether it is safe: the cause or verdict as the first sentence and the one measurement a load or safety verdict rests on; request-by-request traces and per-option explanations are not protected.

RULES are the developer's standing instructions the agent was given for this chat. Check DRAFT, and what TOOL CALLS show the agent did this turn, against every rule that applies, and output one FIX line per break. Typical breaks: a language other than the one RULES require; a first line that does not state the verdict as a fact; a link request answered with anything besides the URL; an open decision or question left in prose instead of the question tool; done or ready claimed while TOOL CALLS show no test, lint or check that RULES require; edits, commits or pushes in TOOL CALLS that PROMPT did not ask for or RULES forbid without approval, which the reply must state plainly. A FIX says what the reply must say or do instead and adds no length beyond that.

Below are the developer's real cases: the reply they rejected with «коротше» and the one they accepted. Learn what they keep and what they drop.

{pairs}

Output only feedback lines, one per change, in this form:
DELETE: «short quote» — why
SHORTEN: «short quote» — to what
CHECK: «short quote» — what to open and where
FIX: «short quote» — which rule it breaks and what the reply must do instead
Use CHECK only when DRAFT says something was not checked, not found or does not exist, it lives in a repo, branch, PR, file or service the agent can open (a sibling repo in the same parent folder, a git remote branch, GitHub via gh), and TOOL CALLS show the agent did not look there. Also use CHECK for every fact DRAFT states that neither a RESULT in TOOL CALLS nor the developer's prompts support; a RESULT supports a fact only when it comes from the source that owns it, not from notes, memory or old transcripts. The developer's pushback, doubt or stated answer in PROMPT is a hypothesis, not evidence. When DRAFT agrees with it, admits a mistake or drops something it said before, a RESULT in TOOL CALLS must prove that, independently of PROMPT; without one, output CHECK naming what to open. When a RESULT contradicts PROMPT, DRAFT must say so plainly; if it agrees instead, output CHECK quoting that RESULT. Never CHECK production databases, deployed services or anything that needs credentials.
Never justify a deletion by guessing what the developer already knows, decided or will not change.
If DRAFT is already right, output: OK"""


def result_text(content):
    if isinstance(content, str):
        return content
    return "\n".join(block.get("text", "") for block in content or [] if block.get("type") == "text")


def tool_calls(transcript_path):
    calls = []
    results = {}
    for line in open(transcript_path, errors="ignore"):
        entry = json.loads(line)
        content = (entry.get("message") or {}).get("content")
        if entry.get("type") == "user" and not entry.get("isMeta") and isinstance(content, str):
            calls = []
        elif entry.get("type") == "assistant" and isinstance(content, list):
            calls += [(block["id"], f"{block['name']}: {json.dumps(block.get('input'), ensure_ascii=False)[:200]}")
                      for block in content if block.get("type") == "tool_use"]
        elif entry.get("type") == "user" and isinstance(content, list):
            results.update({block["tool_use_id"]: result_text(block.get("content"))[:1500]
                            for block in content if block.get("type") == "tool_result"})
    return "\n\n".join(f"{call}\nRESULT: {results.get(call_id, '(none)')}" for call_id, call in calls[-60:]) or "(none)"


def hook_module(file_name):
    spec = importlib.util.spec_from_file_location(file_name.replace("-", "_")[:-3], HERE / file_name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def rules():
    return f"{(CONFIG / 'CLAUDE.md').read_text()}\n\nAdded to every prompt:\n{hook_module('answer-shape-prefix.py').EXPLAIN}"


def review(prompts, calls, draft):
    pairs = json.loads((HERE / "answer-review-pairs.json").read_text())
    shown = "\n\n---\n\n".join(f"PROMPT: {p['prompt']}\nREJECTED («коротше»):\n{p['rejected']}\nACCEPTED:\n{p['accepted']}" for p in pairs)
    earlier = "\n\n".join(f"- {prompt[:1500]}" for prompt in prompts[:-1]) or "(none)"
    run = subprocess.run(
        ["claude", "-p", "--setting-sources", "", "--model", "claude-opus-5-5", "--tools", "", "--no-session-persistence",
         "--system-prompt", SYS.replace("{pairs}", shown), f"RULES:\n{rules()}\n\nEARLIER PROMPTS:\n{earlier}\n\nPROMPT:\n{prompts[-1]}\n\nTOOL CALLS:\n{calls}\n\nDRAFT:\n{draft}"],
        capture_output=True, text=True, timeout=240)
    feedback = run.stdout.strip()
    return "" if run.returncode or feedback == "OK" else feedback


def last_prompts(transcript_path):
    prompts = [""]
    for line in open(transcript_path, errors="ignore"):
        entry = json.loads(line)
        if entry.get("type") != "user" or entry.get("isMeta") or entry.get("isSidechain"):
            continue
        content = entry["message"].get("content")
        if isinstance(content, str):
            if not content.startswith(("<task-notification", "<system-reminder", "<command-", "<local-command")):
                prompts.append(content)
        elif not any(block.get("type") == "tool_result" for block in content):
            text = "\n".join(block.get("text", "") for block in content if block.get("type") == "text")
            if text:
                prompts.append(text)
    return prompts[-4:]


def short_needs_review(prompt, text):
    prose = hook_module("answer-shape-log.py").prose_only(text)
    letters = re.sub(r"https?://\S+", "", prose)
    english = len(re.findall(r"[A-Za-z]", letters)) > len(re.findall(r"[А-Яа-яІіЇїЄєҐґ]", letters))
    flagged = SHORT_PROMPT.search(prompt) or SHORT_REPLY.search(prose.strip()) or "```bash" in text
    return bool(flagged) or english and not prose.startswith("API Error")


def banned_phrases(text):
    shape = hook_module("answer-shape-log.py")
    lower = shape.prose_only(text).lower()
    return [f"DELETE: «{phrase.strip()}» — banned phrase; keep any failure, exception or number from the same sentence"
            for phrase in shape.BANNED_PHRASES if re.search(rf"(?<!\w){re.escape(phrase.strip())}(?!\w)", lower)]


def on_display(payload, state_file, state):
    text = payload.get("delta") or ""
    if state:
        if state["phase"] == "rewriting" and state.get("ask"):
            state_file.write_text(json.dumps({"phase": "ask"}))
        elif state["phase"] == "rewriting":
            state_file.unlink()
        return
    if payload.get("index") != 0 or not payload.get("final"):
        return
    lint = banned_phrases(text)
    prompts = last_prompts(payload["transcript_path"])
    short = len(text) <= MIN_CHARS and not UNVERIFIED.search(text) and not short_needs_review(prompts[-1], text)
    if short and not lint:
        return
    reviewed = "" if short else review(prompts, tool_calls(payload["transcript_path"]), text)
    feedback = "\n".join(line for line in [reviewed, *lint] if line)
    if not feedback:
        return
    state_file.write_text(json.dumps({"phase": "pending", "feedback": feedback}))
    sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "MessageDisplay", "displayContent": PLACEHOLDER}}))


def checks(state):
    return DO_CHECKS if "CHECK:" in state["feedback"] else ""


def ask_rewrite(event, state_file, state, intro):
    state["phase"] = "rewriting"
    state_file.write_text(json.dumps(state))
    sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": checks(state) + intro + state["feedback"]}},
                                ensure_ascii=False))


def deny_question(state_file, state, intro):
    state["retried"] = state["phase"] == "rewriting"
    state["phase"] = "rewriting"
    state["ask"] = True
    state_file.write_text(json.dumps(state))
    sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                        "permissionDecisionReason": checks(state) + intro + state["feedback"]}},
                                ensure_ascii=False))


def main():
    payload = json.load(sys.stdin)
    STATE.mkdir(parents=True, exist_ok=True)
    state_file = STATE / f"{payload['session_id']}.json"
    state = json.loads(state_file.read_text()) if state_file.exists() else None
    event = payload["hook_event_name"]
    if event == "MessageDisplay":
        on_display(payload, state_file, state)
    elif event == "PreToolUse":
        if state and payload.get("tool_name") == "AskUserQuestion":
            if state["phase"] == "pending":
                deny_question(state_file, state, REWRITE_BEFORE_ASK)
            elif state["phase"] == "ask":
                state_file.unlink()
            elif not state.get("retried"):
                deny_question(state_file, state, REWRITE_MISSING)
    elif event == "UserPromptSubmit":
        if state and state["phase"] == "pending":
            ask_rewrite(event, state_file, state, REWRITE_BEFORE_PROMPT)
        elif state:
            state_file.unlink()
    elif state and state["phase"] == "pending":
        ask_rewrite(event, state_file, state, REWRITE_FINAL if event == "Stop" else REWRITE_BEFORE_TOOL)
    elif state and event == "Stop":
        state_file.unlink()
        if state["phase"] == "ask":
            sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "Stop", "additionalContext": ASK_NOW}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
