---
title: "The renewed token asks for 89 days: Yeshiva's Canvas caps it at 90"
date: 2026-09-05
status: accepted
owner: Ari
---

**Decision.** `NEW_TOKEN_DAYS` is 89. The self-renewal decision earlier
today said Canvas allows 120 days and asked for 119; that is Canvas's own
ceiling, and Yeshiva's instance sets a lower one. This supersedes the
120-day figure in that decision and the 119-day request. The mechanism is
unchanged.

**Why.** Probed live on 2026-09-05 against `yu.instructure.com` with
throwaway tokens, each deleted on creation:

| asked for | answer |
|---|---|
| 119 days | 400, "Expiration date cannot be more than 90 days in the future" |
| 91 days | 400, same |
| 90 days | 200 |

At 119 the first automatic renewal would have been refused a week before
2026-11-05, and the sweep would have run on the dying token with only a
warning in a log nobody reads. The 90-day observation in the
set_canvas_token decision of the same day was right.

**Cost.** Renewal now happens every twelve weeks instead of every
seventeen. Nothing else changes; the student still never touches the token.
