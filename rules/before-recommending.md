# Before «I recommend X»

A recommendation is an artefact like code and passes the same test: «under what sequence of events
does this give the wrong result?» - especially when X deletes data, removes a safety net or weakens a
guard.

- **Build the counter-scenario first** (inputs, order of events, a concurrent writer) in which X
  breaks. Found one - weigh it and show it. Not found - keep looking, at least along concurrency (who
  else reads and writes), timing (the event earlier or later), a repeated call, and the invariants of
  the surrounding code (locks, caches, flags). A check against one criterion («matches what we agreed»,
  «it compiles», «the test is green») is not a check.
- **A changed premise reopens what rested on it.** When his choice replaces the model a design stands
  on, list the earlier decisions that assumed the old model before the next question, and re-ask
  them in turn; a decision carried over unexamined is an artefact of the dead model.
- **Propose only actions that can work** - leverage he actually has, a method the data can
  carry (count the sample first).
- **A check for others' code is run against the live code it will judge before it is
  drafted**: count where that code already breaks it.
