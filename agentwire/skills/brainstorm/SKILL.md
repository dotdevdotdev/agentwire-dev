---
name: brainstorm
description: Get five independent takes on a decision, plan, name or design (critic, devil's advocate, historian, gut check, conscience) and one merged recommendation. Use only when the user types /brainstorm or asks for a council or second opinions. When they just say "brainstorm" or want to talk an idea through, discuss it with them instead.
---

<!-- Shipped with AgentWire: `agentwire hooks install` replaces this file. -->

1. Write the question in one or two sentences, with the facts and constraints a stranger would need. If a missing fact would change every answer, ask the user for it first.
2. Start five subagents in parallel, in one message. Give each the same question and facts, one perspective below, and these rules: read-only, answer in under 150 words, take a position, name the one thing that would change your mind.
   - **Critic:** find the weakest part of the plan and how it fails in practice.
   - **Devil's advocate:** make the strongest honest case for the opposite choice.
   - **Historian:** say what happened when this was tried before, in this project (git log, docs, issues) or elsewhere. Cite it, or say there is no precedent.
   - **Gut check:** give the immediate reaction of someone who has to live with it daily. Is it simple? Would they want it?
   - **Conscience:** say who bears the cost or risk, and whether the user would be comfortable explaining the choice to them.
3. Merge the takes into one answer, here in the conversation:
   - your recommendation, first and in one sentence;
   - the strongest reasons for it, and the objection that came closest to changing it;
   - where the takes disagreed, naming the perspective;
   - what would change the recommendation.

Judge the arguments, not the vote count. Say so if a take was weak or two takes merely repeat each other. Don't paste the five takes; offer them.
