#!/usr/bin/env python3
"""Fix mojibake in source files: text that was UTF-8 decoded as CP437.

Example: '·' (UTF-8 C2 B7) read as CP437 becomes '┬╖'.
Reverse: '┬╖'.encode('cp437').decode('utf-8') -> '·'
"""
import sys
from pathlib import Path

MIN_CP = 0x80


def demojibake(text: str) -> str:
    result = []
    i = 0
    fixes = 0
    while i < len(text):
        ch = text[i]
        try:
            first = ch.encode("cp437")
        except UnicodeEncodeError:
            result.append(ch)
            i += 1
            continue
        # UTF-8 lead bytes are C2..F4; CP437 glyphs mapping to those bytes are candidates
        if not (0xC2 <= first[0] <= 0xF4):
            result.append(ch)
            i += 1
            continue
        best = None
        for length in range(2, 5):
            seq = text[i:i + length]
            if len(seq) != length:
                break
            try:
                raw = seq.encode("cp437")
                decoded = raw.decode("utf-8")
                if decoded and all(ord(c) >= 0x80 for c in decoded):
                    best = (length, decoded)
            except (UnicodeEncodeError, UnicodeDecodeError):
                continue
        if best:
            result.append(best[1])
            i += best[0]
            fixes += 1
        else:
            result.append(ch)
            i += 1
    return "".join(result), fixes


def main():
    paths = []
    for arg in sys.argv[1:]:
        p = Path(arg)
        if p.is_dir():
            paths.extend(p.rglob("*.ts"))
            paths.extend(p.rglob("*.tsx"))
        elif p.is_file():
            paths.append(p)
    total_fixes = 0
    changed_files = 0
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            print(f"SKIP (not utf-8): {path}")
            continue
        new_text, fixes = demojibake(text)
        if fixes:
            path.write_text(new_text, encoding="utf-8", newline="")
            print(f"FIXED {fixes:3d} in {path}")
            total_fixes += fixes
            changed_files += 1
    print(f"\nTotal: {total_fixes} fixes in {changed_files} files")


if __name__ == "__main__":
    main()
