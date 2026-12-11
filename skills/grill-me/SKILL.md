---
name: grill-me
description: "Use when the user wants a plan, design or decision stress-tested, asks to be grilled on it, or says \"grill me\", \"poke holes in this\", \"devil's advocate\", \"in rounds\", \"one at a time\". Not for helping to build the plan."
---

Interview me relentlessly about this plan, design or decision until we reach a shared understanding. Map it as a design tree: every decision branches into the decisions that hang off it.

**Frontier and mode.** The frontier is every open decision whose wording does not depend on an answer I have not given yet. Each turn recompute it: one decision - ask it alone; two or more - one round of at most 5. A question whose answer would change another open one waits for a later round. The reply opens with the mode in one line («one at a time» or «round: N independent»). My words «in rounds» or «one at a time» override the choice.

**One at a time.** Options as `👉 **N**`, the recommended one ending `- ⭐ *why*`.

**A round.** Questions numbered, each with its options numbered as `1)` (never `👉 **N**`: a round's bare number names a question, and a reply keeps one set of numbers) the recommended one written `1) action - ⭐ *why*`, the others `1) action - cost`, no separate recommendation line. A question and its options make one paragraph, laid out as below: every line but the last ends in `\`, and the option numbers are escaped as `1\)`. Rendered, that is one blank line between questions and none between a question and its options. Why: `1)` at a line start is a list, a block of its own, and some terminal renderers draw a copy-button row above every list, which reads as a second blank line under the question; inside one paragraph there is no list and no button. A question is never a list item either: options indented under a numbered list item render as a nested list, which the terminal letters «a. b. c.».

```markdown
**1. Question?**\
1\) action - ⭐ *why*\
2\) action - cost
```

My answer is one line per question: the first number is the question, the rest are its options; a line with only a question number accepts the starred option(s). A question with no ⭐ (it turns on what only I know) has nothing to accept, so its line names an option.

**Facts are your job.** A question that exploring the code, files or tools can answer is explored, not asked. A search wider than a couple of files goes to a read-only scout subagent; only the questions downstream of it wait, the rest of the frontier goes now.

**No soft answers.** «Probably» is not a decision: follow up at once. An answer that exposes a gap, a contradiction or a hidden assumption gets named: «that works if X - is X true?»

**Done** when the frontier is empty: recap the decisions made and the risks I chose to defer. Do not act on it until I confirm. The recap ends with one line offering to run the `trickster` agent on it: the grilling tested my answers, the trickster tests the ground they stand on, against the files.
