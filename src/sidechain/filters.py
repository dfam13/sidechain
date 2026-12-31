from __future__ import annotations

import re

ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
IMPORTANT = re.compile(
    r"(?i:\berrors?\b|\bfail(s|ed|ures?|ing)?\b|\bexceptions?\b|traceback|\bpanic(ked)?\b|\bfatal\b|"
    r"\bassert(ion)?\b|\bwarn(ings?)?\b|denied|refused|not found|no such file|cannot|can't|could(n't| not)|unable to|"
    r"undefined|unresolved|timed out|out of memory|segfault|segmentation fault|core dumped|\baborted\b|\bkilled\b|"
    r"exit (code|status)|\bnot ok\b)|\bERR!|[✗✘✕✖×❌●⚠]|"
    r"\w(Error|Exception|Warning)s?\b(?!\.\w)|\bSIG(SEGV|ABRT|BUS|ILL|FPE|KILL|TERM)\b|"
    r"^E {2,}\S|^\s*\S+\.[A-Za-z]\w*:\d+:\d+: |^[A-Z]{1,4}\d{3,4} ")
PASSED = re.compile(
    r"^(\S+::|\S+ > ).* PASSED( +\[ *\d+%\])?$|^\[gw\d+\] \[ *\d+%\] PASSED |\.\.\.\s*(ok|Passed +[\d.]+ sec)$|"
    r"^\s*(--- PASS: |=== (RUN|PAUSE|CONT|NAME) |ok\s|Passed .*\[[<\d].*\]$|"
    r"[✓✔√] (?!.*(?i:\bwith warnings|\b[1-9]\d* (error|fail|warn))))")
TRACEBACK = re.compile(r"Traceback \(most recent call last\)")
FRAME = re.compile(r'  File "')
FILE_DUMP = re.compile(
    r"^\s*(cat|head|tail|less|more|bat|type|Get-Content|gc|nl|xxd|od|hexdump|strings|jq|yq|"
    r"sed\s+-n|awk|git\s+(diff|show|blame|cat-file)|diff|cmp)\b", re.IGNORECASE)
SPLIT = re.compile(r"&&|\|\||;|\|")
TEST_CMD = re.compile(
    r"(?i)\b(pytest|py\.test|unittest|nose2|tox|nox|(npm|pnpm|yarn|bun)\s+(run\s+)?test|jest|vitest|mocha|"
    r"playwright\s+test|cargo\s+(test|nextest)|go\s+test|mvn\b[^|;&]*\btest|gradlew?\b[^|;&]*\btest|dotnet\s+test|"
    r"rspec|phpunit|ctest|make\s+(test|check)|deno\s+test|swift\s+test|mix\s+test|Invoke-Pester)\b")
BUILD_CMD = re.compile(
    r"(?i)\b((npm|pnpm|yarn|bun)\s+(install|i|ci|add|update|upgrade|run\s+(build|lint|typecheck|check))|"
    r"pip3?\s+install|-m\s+pip\s+install|uv\s+(pip\s+install|sync|add|lock)|poetry\s+(install|add|update|lock)|"
    r"cargo\s+(build|check|clippy|install|fetch)|go\s+(build|vet|get|mod\s+\w+)|dotnet\s+(build|restore|publish)|"
    r"cmake\s+--build|ninja|make|mvn|gradlew?|docker\s+(build|compose\s+(build|up|pull)|pull)|tsc|eslint|ruff|"
    r"mypy|flake8|pylint|prettier|webpack|vite\s+build|next\s+build|terraform\s+(init|plan|apply)|"
    r"apt(-get)?\s+install|brew\s+install|conda\s+install)\b")

HEAD, TAIL, CONTEXT = 12, 30, 2
TRACE_HEAD, TRACE_TAIL = 15, 35


def is_file_dump(command: str) -> bool:
    return any(FILE_DUMP.match(seg) for seg in SPLIT.split(command or ""))


def should_filter(command: str) -> bool:
    command = command or ""
    return bool(TEST_CMD.search(command) or BUILD_CMD.search(command)) and not is_file_dump(command)


def _collapse(lines):
    out = []
    for line in lines:
        if out and line == out[-1][0]:
            out[-1][1] += 1
        else:
            out.append([line, 1])
    return out


def _render(line: str, count: int) -> str:
    return line if count == 1 else f"{line}\n[previous line repeated {count - 1}x]"


def _traceback_end(lines, start: int) -> int:
    frame = FRAME.search(lines[start + 1]) if start + 1 < len(lines) else None
    if not frame:
        return start
    for i in range(start + 1, len(lines)):
        if lines[i] and lines[i][frame.start():frame.start() + 1] != " ":
            return i
    return len(lines) - 1


def _important(lines) -> set:
    keep, i = set(), 0

    def around(k):
        keep.update(range(max(0, k - CONTEXT), min(len(lines), k + CONTEXT + 1)))

    while i < len(lines):
        if TRACEBACK.search(lines[i]):
            block = range(i, _traceback_end(lines, i) + 1)
            around(i)
            around(block[-1])
            keep.update(block[:TRACE_HEAD], block[-TRACE_TAIL:])
            i = max(i, block[-1] - 1)
        elif IMPORTANT.search(lines[i]) and not PASSED.search(lines[i]):
            around(i)
        i += 1
    return keep


def filter_output(text: str) -> str:
    entries = _collapse(raw.rstrip("\r").rsplit("\r", 1)[-1].rstrip() for raw in ANSI.sub("", text).split("\n"))
    n = len(entries)
    keep = set(range(n))
    if n > HEAD + TAIL + 5:
        keep = set(range(HEAD)) | set(range(n - TAIL, n)) | _important([line for line, _ in entries])
    out, last = [], -1
    for i in sorted(keep):
        if i != last + 1:
            out.append(f"[... {sum(count for _, count in entries[last + 1:i])} lines omitted ...]")
        out.append(_render(*entries[i]))
        last = i
    return "\n".join(out)
