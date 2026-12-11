---
name: tracer-bullet
description: "Use when planning or starting work that crosses several parts - components, layers, targets, machines - and when reporting progress on such work."
---

# The thinnest working path first (tracer-bullet)

Why:

- a part polished before anything runs end to end meets its first real check last, and a wrong
  assumption is by then built into everything around it (aihero.dev/tracer-bullets);
- he measures progress by the result he asked for, not by finished parts.

Rules:

- Work that crosses several parts (components, layers, targets) starts with slice 1: the thinnest
  path through every part to the result he asked for - crude, but working and checked by a test or
  by him. The other slices are named in the plan, so none drops out once slice 1 works.
- Depth - edge cases, measurements, polishing one part - comes after slice 1, except a check that
  slice 1 itself rests on (a feasibility probe before building is part of slice 1, not depth).
- Every progress report says how far the result is ("one step to the first translation: a tab with
  the copy"). A list of finished parts alone is not a progress report.
- A change in one place is made directly, with no slice plan.
