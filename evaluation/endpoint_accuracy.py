"""RQ1 — Uç nokta ve istemci çağrısı tespitinin kesinliği / duyarlılığı.

İki adım:

    # 1) Aday listesi: CodeMap'in bulduklarıyla bağımsız bir metin taramasının
    #    (düzenli ifadeler, ayrıştırıcı yok) birleşimi, CSV olarak
    python -m evaluation.endpoint_accuracy candidates <yerel checkout> --scope "ts-*"

    # 2) "label" sütununu doldurun: 1 = gerçek uç nokta / istemci çağrısı,
    #    0 = değil. Tespit edilen satırlarda "details_ok": yöntem ve yol doğru mu?
    python -m evaluation.endpoint_accuracy score evaluation/data/train-ticket/endpoints.csv

Bağımsız tarama yalnızca aday üretir; doğru cevap etiketlerdir. Tarama bilerek
geniştir (her ``*Mapping`` anotasyonu, her ``$.ajax`` / ``$http`` / ``fetch``,
her ``RestTemplate`` metodu), böylece CodeMap'in kaçırdıkları da listeye girer.
Test dosyaları kapsam dışıdır (Mockito taslakları gerçek çağrı değildir).

Kesinlik: tespit edilenlerden gerçek ve ayrıntısı (yöntem + yol) doğru olanlar.
Duyarlılık: gerçek olanlardan doğru tespit edilenler.
"""

from __future__ import annotations

import argparse
import csv
import fnmatch
import re
import sys
from collections import defaultdict
from pathlib import Path

from evaluation.edge_precision import FALSE_LABELS, TRUE_LABELS, wilson

DATA = Path(__file__).parent / "data"
FIELDS = ["id", "kind", "method", "path", "file", "line", "detected", "scanned",
          "detected_method", "detected_path", "matches", "label", "details_ok", "note"]

SKIP_DIRS = {"node_modules", ".git", "target", "build", "dist", "vendor"}
VENDOR_RE = re.compile(
    r"(\.min\.js$|/(jquery|angular|vue|bootstrap|echarts|iscroll|cropper)[\w.-]*\.js$)", re.I)
TEST_RE = re.compile(r"(^|/)(src/test|tests?|__tests__)/|(Test|Tests|_test|\.test|\.spec)\.\w+$")

# --- Bağımsız tarama -------------------------------------------------------------

_STRING = r'"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\''
STRING_RE = re.compile(_STRING)
JAVA_MAPPING_RE = re.compile(r"@(Get|Post|Put|Delete|Patch|Request)Mapping\b")
JAVA_CLASS_RE = re.compile(r"\b(class|interface)\s+\w+")
JAVA_CLIENT_RE = re.compile(
    r"\b(\w+)\s*\.\s*(exchange|getForObject|getForEntity|postForObject|postForEntity|"
    r"patchForObject|put|delete)\s*\(")
JS_CLIENT_RE = re.compile(
    r"(\$|jQuery)\s*\.\s*(ajax|get|post|getJSON)\s*\(|\$http\s*(\.\s*(get|post|put|delete))?\s*\(|"
    r"\baxios\s*(\.\s*(get|post|put|delete|patch))?\s*\(|(?<![\w.])fetch\s*\(|new\s+XMLHttpRequest")
JS_ROUTE_RE = re.compile(r"\b(app|router|\w*[rR]outer)\s*\.\s*(get|post|put|delete|patch|all)\s*\(\s*(['\"])")
PY_DECORATOR_RE = re.compile(r"^\s*@\w+(?:\.\w+)*\.(route|get|post|put|delete|patch)\s*\(", re.M)
PY_TORNADO_RE = re.compile(r"\(\s*r?(['\"])(/[^'\"]*)\1\s*,\s*(\w+Handler)\s*\)")
PY_CLIENT_RE = re.compile(r"\b(requests|httpx|session|urllib\.request)\s*\.\s*"
                          r"(get|post|put|delete|patch|urlopen|Request)\s*\(")
GO_ROUTE_RE = re.compile(r"\b\w+\s*\.\s*(Get|Post|Put|Delete|HandleFunc|Handle)\s*\(\s*\"")
VERB_RE = re.compile(r"\b(GET|POST|PUT|DELETE|PATCH)\b", re.I)


def _balanced(text: str, start: int) -> str:
    """``start``'taki açılış parantezinden kapanışına kadar (dizeler atlanarak)."""
    depth, i = 0, start
    while i < len(text):
        ch = text[i]
        if ch in "\"'":
            end = STRING_RE.match(text, i)
            i = end.end() if end else i + 1
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return text[start + 1:i]
        i += 1
    return text[start + 1:]


def _first_string(args: str) -> str:
    match = STRING_RE.search(args)
    return match.group(0)[1:-1] if match else ""


def _concat_path(args: str) -> str:
    """İlk argümandaki "/a/" + id + "/b" birleşimini {}'li yola çevirir."""
    first = _top_level_split(args)[0] if args.strip() else ""
    parts, cursor = [], 0
    for match in STRING_RE.finditer(first):
        if first[cursor:match.start()].replace("+", "").strip():
            parts.append("{}")
        parts.append(match.group(0)[1:-1])
        cursor = match.end()
    if first[cursor:].replace("+", "").strip():
        parts.append("{}")
    return "".join(parts)


def _top_level_split(args: str) -> list[str]:
    parts, depth, cur, i = [], 0, [], 0
    while i < len(args):
        ch = args[i]
        if ch in "\"'":
            end = STRING_RE.match(args, i)
            j = end.end() if end else i + 1
            cur.append(args[i:j])
            i = j
            continue
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
        i += 1
    parts.append("".join(cur))
    return parts


def _line(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _commented(text: str, pos: int) -> bool:
    start = text.rfind("\n", 0, pos) + 1
    return text[start:pos].lstrip().startswith(("//", "#", "*", "/*"))


def scan_java(rel: str, text: str) -> list[dict]:
    found = []
    class_match = JAVA_CLASS_RE.search(text)
    class_pos = class_match.start() if class_match else 0
    prefix = ""
    for match in JAVA_MAPPING_RE.finditer(text):
        if _commented(text, match.start()):
            continue
        paren = text.find("(", match.end())
        args = _balanced(text, paren) if paren != -1 and not text[match.end():paren].strip() else ""
        path = _first_string(args)
        if match.start() < class_pos:
            prefix = path
            continue
        verb = match.group(1)
        methods = [verb.upper()] if verb != "Request" else \
            [m.upper() for m in re.findall(r"RequestMethod\.(\w+)", args)] or ["ANY"]
        for method in methods:
            found.append({"kind": "endpoint", "method": method, "path": _join(prefix, path),
                          "file": rel, "line": _line(text, match.start())})
    for match in JAVA_CLIENT_RE.finditer(text):
        receiver, name = match.group(1), match.group(2)
        if name in {"put", "delete"} and "emplate" not in receiver:
            continue  # map.put, list.delete ...
        if _commented(text, match.start()):
            continue
        args = _balanced(text, match.end() - 1)
        if name == "exchange":
            verb = re.search(r"HttpMethod\.(\w+)", args)
            method = verb.group(1).upper() if verb else "?"
        else:
            method = re.match(r"get|post|patch|put|delete", name).group(0).upper()
        found.append({"kind": "client", "method": method, "path": _concat_path(args),
                      "file": rel, "line": _line(text, match.start())})
    return found


def scan_js(rel: str, text: str) -> list[dict]:
    found = []
    for match in JS_CLIENT_RE.finditer(text):
        if _commented(text, match.start()):
            continue
        paren = text.find("(", match.start())
        args = _balanced(text, paren) if paren != -1 else ""
        url = re.search(r"\burl\s*:\s*(.+)", args)
        path = _concat_path(url.group(1)) if url else _concat_path(args)
        verb = re.search(r"\b(?:type|method)\s*:\s*['\"](\w+)", args) or \
            re.search(r"\.\s*(get|post|put|delete|patch|getJSON)\s*\($", text[match.start():paren + 1])
        method = verb.group(1).upper().replace("GETJSON", "GET") if verb else "GET"
        found.append({"kind": "client", "method": method, "path": path,
                      "file": rel, "line": _line(text, match.start())})
    for match in JS_ROUTE_RE.finditer(text):
        if _commented(text, match.start()):
            continue
        args = _balanced(text, text.find("(", match.start()))
        found.append({"kind": "endpoint", "method": match.group(2).upper().replace("ALL", "ANY"),
                      "path": _first_string(args), "file": rel, "line": _line(text, match.start())})
    return found


def scan_python(rel: str, text: str) -> list[dict]:
    found = []
    for match in PY_DECORATOR_RE.finditer(text):
        args = _balanced(text, match.end() - 1)
        verb = match.group(1).upper()
        methods = [m.upper() for m in re.findall(r"['\"](\w+)['\"]", args.split("methods", 1)[1])] \
            if verb == "ROUTE" and "methods" in args else ["GET" if verb == "ROUTE" else verb]
        for method in methods:
            found.append({"kind": "endpoint", "method": method, "path": _first_string(args),
                          "file": rel, "line": _line(text, match.start())})
    for match in PY_TORNADO_RE.finditer(text):
        handler = re.search(rf"class\s+{match.group(3)}\b.*?(?=\nclass\s|\Z)", text, re.S)
        verbs = re.findall(r"def\s+(get|post|put|delete|patch)\s*\(", handler.group(0)) if handler else []
        for verb in verbs or ["ANY"]:
            found.append({"kind": "endpoint", "method": verb.upper(), "path": match.group(2),
                          "file": rel, "line": _line(text, match.start())})
    for match in PY_CLIENT_RE.finditer(text):
        if match.group(2) == "urlopen":
            continue  # Request(...) satırı sayılır
        args = _balanced(text, match.end() - 1)
        url = re.search(r"\burl\s*=\s*([^,]+)", args)
        found.append({"kind": "client", "method": match.group(2).upper().replace("REQUEST", "GET"),
                      "path": _concat_path(url.group(1) if url else args),
                      "file": rel, "line": _line(text, match.start())})
    return found


def scan_go(rel: str, text: str) -> list[dict]:
    found = []
    for match in GO_ROUTE_RE.finditer(text):
        args = _balanced(text, text.find("(", match.start()))
        verb = match.group(1).upper()
        method = verb if verb in {"GET", "POST", "PUT", "DELETE"} else "ANY"
        found.append({"kind": "endpoint", "method": method,
                      "path": _first_string(args), "file": rel, "line": _line(text, match.start())})
    return found


SCANNERS = {".java": scan_java, ".js": scan_js, ".ts": scan_js, ".py": scan_python, ".go": scan_go}


def _join(prefix: str, path: str) -> str:
    return "/" + "/".join(s for s in f"{prefix}/{path}".split("/") if s)


def in_scope(rel: str, scope: str) -> bool:
    top = rel.split("/", 1)[0]
    return (not scope or fnmatch.fnmatch(top, scope)) and not TEST_RE.search(rel) \
        and not VENDOR_RE.search(rel) and not SKIP_DIRS.intersection(rel.split("/"))


def scan(root: Path, scope: str) -> list[dict]:
    found = []
    for path in sorted(root.rglob("*")):
        scanner = SCANNERS.get(path.suffix)
        rel = path.relative_to(root).as_posix()
        if scanner is None or not path.is_file() or not in_scope(rel, scope):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        found.extend(scanner(rel, text))
    return found


# --- CodeMap'in buldukları ve birleştirme ---------------------------------------

def detect(root: Path, scope: str) -> list[dict]:
    from backend.app.code_parser import CodeParser
    from backend.app.components import detect_components

    components = detect_components(CodeParser().parse_laast(str(root)))
    found = []
    for e in components.endpoints:
        if in_scope(e.file, scope):
            found.append({"kind": "endpoint", "method": e.method, "path": e.path,
                          "file": e.file, "line": e.line, "matches": ""})
    for c in components.client_calls:
        if in_scope(c.file, scope):
            found.append({"kind": "client", "method": c.method, "path": c.path, "file": c.file,
                          "line": c.line, "matches": " ".join(m.split("::", 1)[1] for m in c.matches)})
    return found


def merge(detected: list[dict], scanned: list[dict]) -> list[dict]:
    """Aynı dosyada aynı satır (±2) ve türdeki kayıtlar tek satır olur."""
    rows: list[dict] = []
    by_file: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for item in scanned:
        row = {**item, "scanned": 1, "detected": 0}
        rows.append(row)
        by_file[(item["kind"], item["file"])].append(row)
    for item in detected:
        candidates = [r for r in by_file[(item["kind"], item["file"])]
                      if not r["detected"] and abs(int(r["line"]) - int(item["line"])) <= 2
                      and (item["kind"] == "client" or _same_route(r, item)
                           or (r["line"] == item["line"] and r["method"] in {item["method"], "ANY"}))]
        if candidates:
            row = min(candidates, key=lambda r: abs(int(r["line"]) - int(item["line"])))
        else:
            row = {"kind": item["kind"], "method": "", "path": "", "file": item["file"],
                   "line": item["line"], "scanned": 0}
            rows.append(row)
        row.update(detected=1, detected_method=item["method"], detected_path=item["path"],
                   matches=item.get("matches", ""))
    rows.sort(key=lambda r: (r["kind"], r["file"], int(r["line"])))
    for index, row in enumerate(rows, 1):
        row["id"] = index
    return rows


def _norm(path: str) -> str:
    return re.sub(r"\{[^}]*\}", "{}", path.rstrip("/").lower()) or "/"


def _same_route(a: dict, b: dict) -> bool:
    return a["method"] in {b["method"], "ANY"} and _norm(a["path"]) == _norm(b["path"])


def candidates(root: Path, scope: str, out: Path, commit: str = "") -> str:
    rows = merge(detect(root, scope), scan(root, scope))
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        f.write(f"# root={root.name} commit={commit or '?'} scope={scope}\n")
        writer = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    both = sum(1 for r in rows if r["detected"] and r["scanned"])
    return f"{out}: {len(rows)} aday ({both} ikisinde de, " \
           f"{sum(1 for r in rows if r['detected'] and not r['scanned'])} yalnızca CodeMap'te, " \
           f"{sum(1 for r in rows if r['scanned'] and not r['detected'])} yalnızca taramada)"


# --- Puanlama --------------------------------------------------------------------

def _flag(value: str) -> bool | None:
    value = (value or "").strip().lower()
    return True if value in TRUE_LABELS else False if value in FALSE_LABELS else None


def _cell(ok: int, n: int) -> str:
    if not n:
        return "—"
    low, high = wilson(ok, n)
    return f"{ok / n * 100:.1f} ({low * 100:.1f} – {high * 100:.1f})"


def score_rows(rows: list[dict]) -> str:
    stats: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0, 0])
    # gerçek, tespit, doğru tespit, eşleşebilir istemci, eşleşmiş istemci
    for row in rows:
        real, detected = _flag(row.get("label", "")), str(row.get("detected", "")).strip() == "1"
        if real is None:
            continue
        bucket = stats[row["kind"]]
        bucket[0] += real
        bucket[1] += detected
        correct = real and detected and _flag(row.get("details_ok", "")) is not False
        bucket[2] += correct
        if row["kind"] == "client" and correct:
            bucket[3] += 1
            bucket[4] += bool((row.get("matches") or "").strip())
    out = ["| Tür | Gerçek | Tespit | Doğru tespit | Kesinlik (%95 GA) | Duyarlılık (%95 GA) | F1 |",
           "|---|---|---|---|---|---|---|"]
    names = {"endpoint": "Uç nokta", "client": "İstemci çağrısı"}
    for kind, (real, detected, correct, *_rest) in sorted(stats.items(), key=lambda kv: kv[0] != "endpoint"):
        precision = correct / detected if detected else 0
        recall = correct / real if real else 0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0
        out.append(f"| {names.get(kind, kind)} | {real} | {detected} | {correct} "
                   f"| {_cell(correct, detected)} | {_cell(correct, real)} | {f1 * 100:.1f} |")
    client = stats.get("client")
    if client and client[3]:
        out.append("")
        out.append(f"Doğru tespit edilen istemci çağrılarının {client[4]} / {client[3]} tanesi "
                   f"bir uç noktaya bağlandı ({client[4] / client[3] * 100:.1f}).")
    return "\n".join(out)


def read_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(line for line in f if not line.startswith("#")))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("candidates", help="CodeMap + bağımsız tarama adaylarını CSV'ye yaz")
    c.add_argument("root", type=Path, help="reponun yerel kopyası")
    c.add_argument("--scope", default="", help="üst klasör kalıbı, ör. 'ts-*'")
    c.add_argument("--commit", default="")
    c.add_argument("--out", type=Path, default=DATA / "endpoints.csv")
    s = sub.add_parser("score", help="etiketlenmiş CSV'den kesinlik / duyarlılık")
    s.add_argument("csv", type=Path)
    args = parser.parse_args(argv)
    if args.command == "candidates":
        print(candidates(args.root, args.scope, args.out, args.commit))
    else:
        print(score_rows(read_rows(args.csv)))


if __name__ == "__main__":
    sys.exit(main())
