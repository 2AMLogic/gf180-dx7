#!/usr/bin/env python3
"""Structural lint for the generated region of WORK_PLAN.md (issue #249).

The Guide role renders the plan body with render_plan_body() and
update_work_plan() compares that output byte-for-byte against the committed
<!-- guide:plan-body:start --> ... end region, so any hand-written edit to
the region guarantees a permanent render mismatch and a revert PR on every
subsequent tick. Two consecutive docs-maintenance PRs (#247, #248) did
exactly that (hand-added *(held)* bullet suffixes, a reworded Backlog
Balance row label, a rewritten ## Ready blurb). This lint turns each such
recurrence into a failing check instead of a merged regression.

It checks the STATIC, state-independent shape only:

  - the marker pair exists (exactly one of each, start before end);
  - the ## headings appear in render_plan_body() order;
  - each section's blurb equals the renderer's literal text (or is absent
    where the renderer emits none);
  - every bullet matches the renderer's format "- **#N**: title" followed
    only by the trailing annotations that section's render appends, in
    render order (see BULLET_SUFFIXES). The renderer appends ` *(held)*`
    to Very Important, Important, PRs Awaiting Review, Proposed, Proposed
    (Architect / Hermit) and Epics bullets (after the section tag, where
    there is one), ` — closes #N, #M` (Approved only) then ` *(held)*` /
    ` *(held: <reason>)*` then ` *(draft: not queued)*` to Approved and
    Operator Attention bullets, and ` — open PR #N (stage)` to Issues with
    Open PRs bullets; a suffix the renderer never appends there, a missing
    suffix it always appends, a second trailing annotation, or a reordered
    pair of them fails. A mid-title *(word)* is not inspected;
  - the Backlog Balance table carries exactly the renderer's eleven row
    labels in order (count values are state-dependent and NOT checked).

It deliberately does NOT check agreement with live forge label state —
whether a section should hold bullets or _None._ right now is unknowable
offline, so this check proves shape fidelity, never content agreement.
Byte-fidelity to a live tick remains update_work_plan()'s job.

Expected headings, blurbs and row labels are held as one literal table
below, citing .loom/roles/guide-documents.md render_plan_body() as
installed at Loom v0.20.192. A Loom resync that changes the renderer turns
this check red, which is the "edit renderer and committed file together"
rule made mechanical.

Exit codes: 0 shape ok, 1 shape violation, 2 could-not-run. Stdlib only.
"""

import os
import re
import sys

START_MARKER = "<!-- guide:plan-body:start -->"
END_MARKER = "<!-- guide:plan-body:end -->"

# Source: .loom/roles/guide-documents.md render_plan_body() (Loom v0.20.192).
OPEN_PR_BLURB = (
    "`loom:issue` issues an open linked PR already holds — native admission "
    "would refuse them (`OPEN_PR`); listed with the PR and its stage, not "
    "counted above.")
# The one blurb the renderer varies: the 200-PR inventory note is appended
# when its open-PR read hits the limit. The unreadable-inventory variant
# never reaches a committed plan — update_work_plan() refuses to write it.
OPEN_PR_LIMIT_NOTE = (
    "_Open-PR inventory hit its 200-PR read limit — open-PR linkage below "
    "may be incomplete._")

# One literal table: (heading, blurb) in render_plan_body() order. blurb is
# None where section() is called with an empty blurb (no blurb line emitted)
# and a tuple when the renderer emits more than one literal.
SECTIONS = [
    ("Operator Attention: Merge-Risk-Hold Pileup",
     "Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — "
     "a human merge decision, or the prerequisite shown, is missing."),
    ("Very Important",
     "`loom:very-important` (one counts per workspace); every stage takes "
     "these first."),
    ("Important", "`loom:important`; taken before unlabelled work."),
    ("Ready",
     "Human-approved issues (`loom:issue`) ready for implementation — "
     "excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), "
     "`loom:building`, and issues with an open linked PR (native admission "
     "`OPEN_PR`; listed under Issues with Open PRs)."),
    ("Issues with Open PRs (Not Dispatchable)",
     (OPEN_PR_BLURB, OPEN_PR_BLURB + " " + OPEN_PR_LIMIT_NOTE)),
    ("In Progress", "Issues currently being built (`loom:building`)."),
    ("PRs Awaiting Review",
     "PRs waiting on Judge (`loom:review-requested`)."),
    ("Approved (Awaiting Merge)",
     "PRs that passed review (`loom:pr`); unmarked PRs are queued for "
     "Champion auto-merge, PRs marked `*(held …)*` are not (the hold "
     "decides), and PRs marked `*(draft: not queued)*` are drafts the "
     "Champion queue skips."),
    ("Proposed", "Issues carrying `loom:curated`."),
    ("Proposed (Architect / Hermit)", None),
    ("Epics", None),
    ("Backlog Balance", None),
]


def _suffix(pattern, label, required=False):
    """One trailing annotation: (regex anchored at the bullet's end, label
    for messages, whether the renderer appends it to every bullet)."""
    return (re.compile(pattern + "$"), label, required)


_STAGE = (r"(?:held|approved|fix in progress|changes requested|in review|draft"
          r"|unlabeled)")
_CLOSES = r" — closes #\d+(?:, #\d+)*"
# open_pr_annotation() picks the noun from the list length: "PR" for one
# entry, "PRs" for two or more.
_PR_ENTRY = rf"#\d+ \({_STAGE}\)"
_OPEN_PR = rf" — open (?:PR {_PR_ENTRY}|PRs {_PR_ENTRY}(?:, {_PR_ENTRY})+)"
HELD = _suffix(r" \*\(held\)\*", "*(held)*")
# approved_hold_suffix() strips or replaces the listed markup characters
# and trims and collapses whitespace. A blocker repository can contain an
# underscore even though the free-text cleanup replaces it. The lookahead
# enforces the renderer's 160-character cap, including spaces.
_HOLD_REASON_CHAR = r"[^*<>\[\]\\`|\s]"
_HOLD_REASON = rf"(?=.{{1,160}}\)\*$){_HOLD_REASON_CHAR}(?: ?{_HOLD_REASON_CHAR})*"
HOLD = _suffix(rf" \*\(held(?:: {_HOLD_REASON})?\)\*",
               "*(held)* or *(held: <reason>)*")
HOLD_REQUIRED = (HOLD[0], HOLD[1], True)
DRAFT = _suffix(r" \*\(draft: not queued\)\*", "*(draft: not queued)*")
CLOSES = _suffix(_CLOSES, "— closes #N, #M")
OPEN_PR = _suffix(_OPEN_PR, "— open PR #N (stage)", required=True)
CURATED = _suffix(r" \*\(curated\)\*", "*(curated)*", required=True)
ARCH_OR_HERMIT = _suffix(r" \*\((?:architect|hermit)\)\*",
                         "*(architect)* or *(hermit)*", required=True)

# Per bullet section, the annotations render_plan_body() appends, in render
# order. Ready and In Progress render the bare title, so they take no entry.
BULLET_SUFFIXES = {
    "Operator Attention: Merge-Risk-Hold Pileup": (HOLD_REQUIRED, DRAFT),
    "Very Important": (HELD,),
    "Important": (HELD,),
    "Issues with Open PRs (Not Dispatchable)": (OPEN_PR,),
    "PRs Awaiting Review": (HELD,),
    "Approved (Awaiting Merge)": (CLOSES, HOLD, DRAFT),
    "Proposed": (CURATED, HELD),
    "Proposed (Architect / Hermit)": (ARCH_OR_HERMIT, HELD),
    "Epics": (HELD,),
}

# Any trailing annotation at all, left on a title after the section's own
# suffixes are stripped: a second annotation, a renderer suffix the section
# does not emit or cannot produce (a malformed one included), or any other
# hand-added " *(...)*". The closes and open-PR forms must run to the end of
# the line: a title may mention "— open PR #402" and carry on in prose. The
# open-PR form here is looser than the slot (any noun, any stage) so that a
# malformed annotation is still caught. A malformed hold reason may contain
# asterisks, but its span ends at the first `)*`, even inside a title.
ANNOTATION_RE = re.compile(
    r"(?: \*\((?:[^*]*|held:(?:(?!\)\*).)*)\)\*"
    r"| — closes #\d+(?:, #\d+)*"
    r"| — open PRs? #\d+ \([^()]*\)(?:, #\d+ \([^()]*\))*)$")

# Backlog Balance row labels, in render_plan_body() order (same source).
BACKLOG_ROWS = [
    "Operator merge-risk holds",
    "Very important",
    "Important",
    "Ready (`loom:issue`, net of holds/building/open-linked-PRs)",
    "In Progress (`loom:building`)",
    "Held, no other bucket",
    "PRs awaiting review",
    "Approved PRs awaiting merge",
    "Curated",
    "Architect / Hermit proposals",
    "Active epics",
]

TABLE_HEADER = "| Bucket | Count |"
TABLE_SEPARATOR = "|------|-------|"
NONE_BODY = "_None._"

# "- **#N**: title" — the only bullet shape render_plan_body() emits.
BULLET_RE = re.compile(r"^- \*\*#\d+\*\*: (.+)$")
COUNT_RE = re.compile(r"^\d+$")


def lint_lines(lines):
    """Return a list of shape-violation messages ([] means shape ok)."""
    errors = []
    starts = [i for i, line in enumerate(lines) if line.strip() == START_MARKER]
    ends = [i for i, line in enumerate(lines) if line.strip() == END_MARKER]
    if not starts:
        errors.append("missing '<!-- guide:plan-body:start -->' marker — "
                      "cannot locate the generated region")
    elif len(starts) > 1:
        errors.append("duplicate '<!-- guide:plan-body:start -->' markers at "
                      f"lines {[i + 1 for i in starts]}")
    if not ends:
        errors.append("missing '<!-- guide:plan-body:end -->' marker — "
                      "cannot locate the generated region")
    elif len(ends) > 1:
        errors.append("duplicate '<!-- guide:plan-body:end -->' markers at "
                      f"lines {[i + 1 for i in ends]}")
    if not starts or not ends:
        return errors
    s_idx, e_idx = starts[0], ends[0]
    if e_idx <= s_idx:
        errors.append(f"end marker (line {e_idx + 1}) appears before start "
                      f"marker (line {s_idx + 1})")
        return errors
    region = lines[s_idx + 1:e_idx]

    headings = [(j, line) for j, line in enumerate(region)
                if line.startswith("## ")]
    if len(headings) != len(SECTIONS):
        errors.append(
            f"found {len(headings)} '## ' headings in the generated region, "
            f"render_plan_body() emits {len(SECTIONS)} "
            f"({', '.join(name for name, _ in SECTIONS)})")
    pairs = list(zip(headings, SECTIONS))
    bounds = [j for j, _ in headings] + [len(region)]
    for k, ((j, line), (name, blurb)) in enumerate(pairs):
        lineno = s_idx + 1 + j + 1  # 1-based file line of the heading
        expected_line = f"## {name}"
        if line != expected_line:
            errors.append(
                f"line {lineno}: heading {line!r} does not match the "
                f"renderer heading {expected_line!r} at position {k + 1} "
                "(wrong name, out of order, or extra spacing)")
            continue
        body = region[j + 1:bounds[k + 1]]
        _check_section_body(errors, body, name, blurb, is_last=(
            k == len(pairs) - 1), heading_lineno=lineno, s_idx=s_idx)
    return errors


def _check_section_body(errors, body, name, blurb, is_last, heading_lineno,
                        s_idx):
    """Check one section's lines after its heading against section()."""
    offset = heading_lineno + 1  # file line number of body[0]
    if not body or body[0] != "":
        errors.append(f"section {name!r} (line {heading_lineno}): missing "
                      "blank line after the heading")
        return
    body = body[1:]
    if blurb is not None:
        blurbs = (blurb,) if isinstance(blurb, str) else blurb
        if not body or body[0] not in blurbs:
            got = body[0] if body else "<section truncated>"
            errors.append(
                f"section {name!r} (line {offset + 1}): blurb mismatch — "
                f"render_plan_body() emits {' or '.join(repr(b) for b in blurbs)}, "
                f"committed region has {got!r}")
            return
        body = body[1:]
        if not body or body[0] != "":
            errors.append(f"section {name!r} (line {offset + 2}): missing "
                          "blank line after the blurb")
            return
        body = body[1:]
    if is_last:
        if body and body[-1] == "":
            errors.append(f"section {name!r}: trailing blank line before the "
                          "end marker — render_plan_body() emits none")
            return
    else:
        if body and body[-1] == "":
            body = body[:-1]  # the renderer's inter-section separator
        if body and body[-1] == "":
            errors.append(f"section {name!r}: more than one blank line before "
                          "the next section heading")
            return
    if not body:
        errors.append(f"section {name!r} (line {offset + 1}): empty section "
                      "body — render_plan_body() emits a body or _None._")
        return
    if name == "Backlog Balance":
        _check_table(errors, body, offset)
        return
    if body == [NONE_BODY]:
        return
    for k, line in enumerate(body):
        lineno = offset + k + 1
        if line == "":
            errors.append(f"section {name!r} (line {lineno}): blank line "
                          "inside the section body")
            continue
        if line == NONE_BODY:
            errors.append(f"section {name!r} (line {lineno}): {NONE_BODY!r} "
                          "mixed with other body lines")
            continue
        m = BULLET_RE.match(line)
        if not m:
            errors.append(
                f"section {name!r} (line {lineno}): line does not match the "
                f"renderer bullet format '- **#N**: title': {line!r}")
            continue
        _check_bullet(errors, name, lineno, m.group(1))


def _emits(slots):
    """Describe the suffixes the renderer appends in a section, for messages."""
    if not slots:
        return "no bullet suffix"
    if len(slots) == 1:
        _, label, required = slots[0]
        return f"only {'the' if required else 'an optional'} {label} bullet suffix"
    parts = [label if required else f"an optional {label}"
             for _, label, required in slots]
    return "only " + " then ".join(parts) + " bullet suffixes"


def _check_bullet(errors, name, lineno, title):
    """Check one bullet title against the section's suffix slots."""
    slots = BULLET_SUFFIXES.get(name, ())
    matched = [False] * len(slots)
    # Right to left: the last slot the renderer appends is the one a
    # trailing annotation can be, and every slot before it is optional or
    # distinguishable by its own literal, so skipping is unambiguous.
    for k in range(len(slots) - 1, -1, -1):
        m = slots[k][0].search(title)
        if m:
            title = title[:m.start()]
            matched[k] = True
    m = ANNOTATION_RE.search(title)
    if m:
        errors.append(
            f"section {name!r} (line {lineno}): unrendered annotation "
            f"{m.group(0).strip()} — render_plan_body() emits "
            f"{_emits(slots)} in this section")
        return
    missing = [slots[k][1] for k in range(len(slots))
               if slots[k][2] and not matched[k]]
    if missing:
        errors.append(
            f"section {name!r} (line {lineno}): missing renderer suffix — "
            f"render_plan_body() always appends {', '.join(missing)} in this "
            "section")


def _check_table(errors, body, offset):
    """Check the Backlog Balance table shape (labels in order; counts free)."""
    name = "Backlog Balance"
    expected = [TABLE_HEADER, TABLE_SEPARATOR] + [
        f"| {label} | <count> |" for label in BACKLOG_ROWS]
    if len(body) != len(expected):
        errors.append(
            f"section {name!r} (line {offset + 1}): table has {len(body)} "
            f"rows, render_plan_body() emits {len(expected)} "
            f"(header, separator, {len(BACKLOG_ROWS)} buckets)")
        return
    if body[0] != TABLE_HEADER or body[1] != TABLE_SEPARATOR:
        errors.append(
            f"section {name!r} (line {offset + 1}): table header mismatch — "
            f"render_plan_body() emits {TABLE_HEADER!r}, "
            f"{TABLE_SEPARATOR!r}, committed region has {body[0]!r}, "
            f"{body[1]!r}")
        return
    for k, line in enumerate(body[2:]):
        lineno = offset + 2 + k + 1
        cells = [c.strip() for c in line.split("|")]
        if (len(cells) != 4 or cells[0] != "" or cells[3] != ""
                or not COUNT_RE.match(cells[2])):
            errors.append(
                f"section {name!r} (line {lineno}): row does not match the "
                f"renderer table-row format '| Bucket | Count |': {line!r}")
            continue
        if cells[1] != BACKLOG_ROWS[k]:
            errors.append(
                f"section {name!r} (line {lineno}): bucket label "
                f"{cells[1]!r} != render_plan_body() label "
                f"{BACKLOG_ROWS[k]!r}")


def main(argv):
    path = argv[1] if len(argv) > 1 else os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "WORK_PLAN.md")
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError as exc:
        print(f"{path}: could not read ({exc})", file=sys.stderr)
        return 2
    errors = lint_lines(lines)
    if errors:
        for err in errors:
            print(f"WORK_PLAN.md generated region: {err}", file=sys.stderr)
        print(f"WORK_PLAN.md generated region: FAIL ({len(errors)} shape "
              "violation(s) vs render_plan_body())", file=sys.stderr)
        return 1
    print("WORK_PLAN.md generated region: shape ok (headings, blurbs, "
          "bullet format and Backlog Balance labels match render_plan_body())")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
