"""Compare bounded Markdown evidence payloads with full-note baselines."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys
from urllib.parse import urlsplit

LIMIT = 2 * 1024 * 1024
H1 = re.compile(r" {0,3}#(?:[ \t]+.*|$)")
H2 = re.compile(r" {0,3}##(?:[ \t]+(.*)|$)")
FENCE = re.compile(r" {0,3}(\x60{3,}|~{3,})(.*)")
HEX = re.compile(r"[a-f0-9]{64}")

class Invalid(ValueError):
    pass

def verify(ok, message):
    if not ok:
        raise Invalid(message)

def pairs(entries):
    out = {}
    for k, v in entries:
        verify(k not in out, f"duplicate JSON key: {k!r}")
        out[k] = v
    return out

def bad_constant(x):
    raise Invalid(f"unsupported JSON constant: {x}")

def read(path):
    with path.open("rb") as f:
        b = f.read(LIMIT + 1)
    verify(len(b) <= LIMIT, "input exceeds 2 MiB")
    return b

def sections(note):
    """Map exact H2 text to unmodified, non-fenced slices of the note."""
    positions, cursor, fence = [], 0, None
    for line in re.findall(r"[^\r\n]*(?:\r\n|\n|\r|$)", note):
        line_text = line.rstrip("\r\n")
        if cursor == 0:
            line_text = line_text.removeprefix("\ufeff")
        m = FENCE.fullmatch(line_text)
        if fence:
            if m and m[1][0] == fence[0] and len(m[1]) >= fence[1] and not m[2].strip(" \t"):
                fence = None
        elif m and (m[1][0] != chr(96) or chr(96) not in m[2]):
            fence = m[1][0], len(m[1])
        elif H1.fullmatch(line_text):
            positions.append((cursor, None))
        elif h := H2.fullmatch(line_text):
            title = (h[1] or "").strip(" \t")
            title = re.sub(r"(?:^|[ \t]+)#+$", "", title).rstrip(" \t")
            positions.append((cursor, title))
        cursor += len(line)
    indexed = defaultdict(list)
    for i,(start,title) in enumerate(positions):
        end = positions[i + 1][0] if i + 1 < len(positions) else len(note)
        if title is not None:
            indexed[title].append(note[start:end])
    return indexed

def local_note(root, value):
    verify(type(value) is str, "note path must be a string")
    p = PurePosixPath(value)
    verify(p.as_posix() == value and not p.is_absolute()
           and all(re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", x) for x in p.parts)
           and p.suffix.lower() == ".md", "expected a local relative Markdown path")
    f = root
    for part in p.parts:
        f = f / part
        verify(not f.is_symlink(), "note path passes through a symlink")
    verify(f.is_file() and f.resolve().is_relative_to(root), "note is not a regular file inside the fixture directory")
    return read(f)

def nonblank(s):
    return type(s) is str and bool(s.strip()) and len(s) <= 2048

def serialized(url, note):
    return len(json.dumps({"url":url,"markdown":note}, ensure_ascii=False, separators=(",",":")).encode("utf-8"))

def percent(x, name):
    verify(type(x) is int and 0 <= x <= 100, name + " must be an integer from 0 to 100")
    return x

def run(manifest):
    cfg = json.loads(read(manifest).decode("utf-8"), object_pairs_hook=pairs, parse_constant=bad_constant)
    verify(type(cfg) is dict and set(cfg) == {"budget_percent", "min_section_percent", "cases"}, "expected budget_percent, min_section_percent, cases")
    budget = percent(cfg["budget_percent"],"budget_percent")
    min_sections = percent(cfg["min_section_percent"],"min_section_percent")
    cases = cfg["cases"]
    verify(type(cases) is list and 0 < len(cases) <= 256, "expected 1–256 cases")
    rows, ids, notes = [], set(), {}
    root = manifest.resolve().parent
    for c in cases:
        verify(type(c) is dict and set(c) == {"id","note","sha256","url","heading","expect_mode","evidence"}, "invalid case fields")
        name, path, digest, url, heading, expect, g = (c[k] for k in ("id","note","sha256","url","heading","expect_mode","evidence"))
        verify(nonblank(name) and name not in ids, "case id must be nonblank and unique")
        ids.add(name)
        verify(nonblank(url),f"{name}: missing citation URL")
        u = urlsplit(url)
        verify(u.scheme == "https" and u.hostname and not u.username and not u.password
               and not any(ch.isspace() or ord(ch) < 32 for ch in url),f"{name}: invalid HTTPS citation URL")
        verify(nonblank(heading) and "\n" not in heading and "\r" not in heading, f"{name}: invalid heading")
        verify(expect in ("section","full_fallback"),f"{name}: invalid expect_mode")
        verify(type(digest) is str and HEX.fullmatch(digest),f"{name}: invalid lowercase digest")
        verify(type(g) is dict and 0 < len(g) <= 32 and all(nonblank(k) and type(v) is list and 0<len(v)<=16 and all(nonblank(w) for w in v) for k,v in g.items()),f"{name}: invalid named evidence groups")
        verify(type(path) is str,f"{name}: note path must be a string")
        if path not in notes:
            raw = local_note(root, path)
            full = raw.decode("utf-8")
            notes[path] = (hashlib.sha256(raw).hexdigest(),full,sections(full))
        got, full, index = notes[path]
        verify(digest == got,f"{name}: stale fixture digest")
        def missing(s):
            return sorted(k for k, alternatives in g.items() if not any(a in s for a in alternatives))
        verify(not missing(full),f"{name}: baseline misses evidence groups {missing(full)}")
        found=index.get(heading,[])
        mode = "section" if len(found) == 1 else "full_fallback"
        returned=found[0] if mode=="section" else full
        loss=missing(returned)
        rows.append({"id":name,"citation_url":url,"selected_heading":heading if mode=="section" else None,
                     "mode":mode,"fallback_reason":None if mode=="section" else ("ambiguous_heading" if found else "missing_heading"),
                     "expected_mode":expect,"full_bytes":serialized(url,full),"returned_bytes":serialized(url,returned),
                     "missing_evidence_groups":loss,"case_pass":mode==expect and not loss})
    full_total=sum(x["full_bytes"] for x in rows)
    actual_total=sum(x["returned_bytes"] for x in rows)
    n_sections=sum(x["mode"]=="section" for x in rows)
    budget_ok=actual_total*100 <= full_total*budget
    coverage_ok=n_sections*100 >= len(rows)*min_sections
    return {"cases":rows,"totals":{"full_bytes":full_total,"returned_bytes":actual_total,
            "section_cases":n_sections,"case_count":len(rows),"budget_percent":budget,"min_section_percent":min_sections,
            "budget_pass":budget_ok,"section_rate_pass":coverage_ok},
            "pass":budget_ok and coverage_ok and all(x["case_pass"] for x in rows)}

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest",type=Path,help="JSON fixture manifest")
    args=parser.parse_args(argv)
    try:
        report=run(args.manifest)
    except (ValueError,OSError,RecursionError,RuntimeError) as e:
        print(f"Invalid fixture: {e}",file=sys.stderr)
        return 2
    print(json.dumps(report,ensure_ascii=True,indent=2))
    return int(not report["pass"])

if __name__ == "__main__":
    sys.exit(main())
