# Note Evidence Gate

When a note tool returns one Markdown section instead of the full note, a
small payload can drop the qualifier that makes a citation accurate. This
offline CLI checks a fixture contract before a section-only response ships.

It compares a requested heading against the full, hash-pinned note. A unique
heading returns its intact section; a missing or duplicate heading falls back
to the full note. Every named evidence group must retain at least one exact
literal, including numbers, scope qualifiers or limits. Dropped evidence is
a failure, not an automatic fallback. An expected-mode check, minimum section
rate, and maximum aggregate byte ratio keep trivial all-full results from
passing a contract made to reduce payload size.

Python 3.10+, standard library only:

    python3 note_evidence_gate.py examples/manifest.json
    python3 -m unittest discover -s tests -v

The example is synthetic. The JSON report gives the citation URL, actual mode,
missing evidence groups, and baseline/candidate bytes, without printing notes.
Exit codes: 0 pass, 1 evidence/mode/budget regression, 2 invalid fixture.

## Fixture format

Create a JSON manifest next to its local Markdown fixture files. See
[examples/manifest.json](examples/manifest.json). Each case uses a unique id,
a relative path and raw SHA-256 of the note, an HTTPS citation URL, the exact
heading label without its Markdown marker, expected mode, and named evidence
groups. Match strings are case-sensitive literals. An evidence group can list
multiple acceptable literals, all within the same declared group. If the full
baseline lacks a group, the fixture itself is invalid. URLs are recorded but
never opened. Budget is a percent of aggregate full-payload size; for example,
75 requires returned bytes to be at most 75% of the full baseline.

The section profile starts at a top-level ATX H2, stops at H1 or H2, and
includes H3+ subsections. Nested Markdown dialects, HTML blocks and Markdown
AST transformations are out of scope. Literal matching is raw: a match in
a comment or code block is not proof that the rendered citation exists.
Common backtick/tilde fenced blocks hide heading-looking lines. Counted bytes
are UTF-8 bytes of a compact JSON object with url and markdown fields, excluding
HTTP framing and compression. This checks evidence retention for known
headings. It is not a search/ranking test, model or tokenizer benchmark,
semantic citation grader, or a substitute for end-to-end answer evaluation.
