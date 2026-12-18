from __future__ import annotations

import re

ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
IMPORTANT = re.compile(
    r"(?i)(\berrors?\b|\bfail(ed|ure|ing)?\b|\bexception\b|traceback|\bpanic\b|\bfatal\b|"
    r"\bassert(ion)?\b|\bwarn(ing)?\b|denied|not found|cannot|can't|undefined|segfault|exit code|"
    r"\bERR!|✗|✘|×)")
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


def is_file_dump(command: str) -> bool:
    return any(FILE_DUMP.match(seg) for seg in SPLIT.split(command or ""))


def should_filter(command: str) -> bool:
    command = command or ""
    return bool(TEST_CMD.search(command) or BUILD_CMD.search(command)) and not is_file_dump(command)


def _collapse(lines):
    out, prev, repeat = [], None, 0
    for line in lines:
        if line == prev:
            repeat += 1
            continue
        if repeat:
            out.append(f"[previous line repeated {repeat}x]")
        out.append(line)
        prev, repeat = line, 0
    if repeat:
        out.append(f"[previous line repeated {repeat}x]")
    return out


def filter_output(text: str) -> str:
    lines = _collapse(raw.rstrip("\r").rsplit("\r", 1)[-1].rstrip() for raw in ANSI.sub("", text).split("\n"))
    n = len(lines)
    if n <= HEAD + TAIL + 5:
        return "\n".join(lines)
    keep = set(range(HEAD)) | set(range(n - TAIL, n))
    for i, line in enumerate(lines):
        if IMPORTANT.search(line):
            keep.update(range(max(0, i - CONTEXT), min(n, i + CONTEXT + 1)))
    out, last = [], -1
    for i in sorted(keep):
        if i != last + 1:
            out.append(f"[... {i - last - 1} lines omitted ...]")
        out.append(lines[i])
        last = i
    return "\n".join(out)
