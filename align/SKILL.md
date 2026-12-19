---
name: align
description: Use only for /align or an explicit request like "let's align first". Compare concrete outcomes to settle a tradeoff together before acting.
allowed-tools: Read, Glob, Grep
---

# Align

Start with the choice that's still open. Take settled constraints as given.
Check the relevant files, examples or prior decisions yourself. If a fact
would settle the question, look it up or run a cheap, reversible check in
isolation. Say what remains uncertain if you can't verify it.

**Show where the options differ.** Pick one case where the choice changes
what happens. Sketch the output, walk through a failure or show a small mock-up.
Give your recommendation and the reason someone might choose differently.
Leave out implementation details that don't affect this choice. If the
example exposes a mistaken premise, revise the question.

**Only ask if plausible answers change what you'd recommend or build.**
Otherwise state the assumption and move on. Ask first about the choice that
would eliminate the most follow-up questions. Wait for the answer and drop
the branches it rules out.

When asking about a simple tradeoff, use one short paragraph for the example,
your pick and the question. Here's the full reply for “quieter build alerts”.

> A build fails at 09:00 and passes on retry at 09:03. Grouping alerts sends
> one page and updates it. Waiting for the retry sends none. I'd wait. Is
> avoiding that page worth three minutes of delay when the failure persists?

Stop when further answers wouldn't change the direction. Sum up what was
settled and flag any consequential assumption still open. Leave the project
untouched unless the user also asked for execution. If they already asked
you to build it after alignment, continue without asking again.
