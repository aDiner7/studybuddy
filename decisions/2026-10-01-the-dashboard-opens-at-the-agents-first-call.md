---
title: The dashboard opens at the agent's first call
date: 2026-10-01
status: accepted
owner: Ari
---

Ari, 2026-10-01, on seeing the setup screens: "You shouldn't be able to
open the dashboard before you've completed onboarding and connected your
agent."

**The decision.** Home is the wizard until setup is done, and setup is done
at the agent's first tool call (milestone `agent_connected`), as it has been
since 2026-09-28. Authorising the connector is not enough: connected is not
working (2026-09-17). No page of the wizard offers Open your dashboard, and
`/onboarding?go=1` does nothing during setup. The wizard hands over to Today
by itself on that first call.

Two accounts are let through. One whose agent has ever called: the
milestone stays, so three quiet nights never send a settled student back. An
expired one: its dashboard is read-only and still theirs, and Open your
dashboard stays on its ended page.

**What this supersedes.** In *Setup says less, and the dashboard waits for
the last page* (earlier today) the gate stopped at the calendar page and the
last page offered Open your dashboard; both are replaced. The reason given
there, that a student who cannot connect an agent must not be held in the
wizard (the trap of 2026-09-25), is overruled: Ari wants no dashboard
without an agent. The rest of that decision stands.

**What it costs.** A student who cannot connect an agent sees only the
wizard: no Today, no Settings, so no Subscribe, no account export or delete
from the page, and no Inbox, so a message an admin sends them is not seen
until their agent calls. Sign out stays in the wizard's footer. A student on
the Claude or ChatGPT free plan has Muse as the way through. Only home is
gated: a page reached by its own address (a note, flashcards) still opens.
