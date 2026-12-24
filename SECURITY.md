# Security

## Report a problem

Please use GitHub's private vulnerability reporting on this repository. Do not put real records in a report.

## What the wall is meant to stop

The outside AI should not learn a value from one person's record through the slot, even when its programs and questions
are written to trick it, as long as the owner only clicks the fixed messages.

| Way out | What stops it | Test |
|---|---|---|
| Reading the file | Encrypted; the guard refuses `.vault` and the owner's pages | `tests/test_guard.py` |
| Program output, error, line number, time | Shown to the owner only | `test_a_crash_tells_the_other_side_nothing` |
| Questions that match one person | Counts under 11 and zero look the same, others are rounded | `test_nobody_and_a_few_people_look_the_same` |
| Comparing answers | Rounding to 5 and a limited number of questions per session make it hard, not impossible | `tests/test_wall.py` |
| Files, network, clever Python | Allow-list of imports and names, separate process, time limit | `tests/test_wall.py` |

## What it does not stop

- Another program on the same user account. Use a separate computer or account for real records.
- An owner who copies a record into the chat, or approves a program and then describes its list.
- One bit per message: the owner's "it worked" or "people are missing" is information. A program could be written so that
  the answer depends on one record. Refuse programs whose purpose you do not understand.
- Leaks that show only over many sessions. Restarting the room starts the question limit again.
- One person can tip a rounded count or a shared phrase over its limit. A name that is also an everyday word removes
  that word from the shared phrases.
- A program can use a lot of memory until its time runs out.
- The Python check is one layer, not a complete sandbox.

## Not claimed

No outside audit has been made. The kit is not certified for HIPAA, GDPR or SOC 2, and using it does not make an
organisation compliant.
