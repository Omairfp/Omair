# Multi-model delegation

The main session is the **manager** (Opus 5.5). It plans, splits work, delegates, and reviews.

| Role | Agent | Model | Access | Use for |
|------|-------|-------|--------|---------|
| Manager | main session | Opus 5.5 | full | plan, break down work, review final result |
| Worker | `worker` | Sonnet 5.5 | read + write + Bash | edits, builds, tests, heavy lifting |
| Scout | `scout` | Haiku 5.5 | read-only | research, lookups, quick exploration |

Rules for the manager:
1. Plan first. Split the task into small, self-contained pieces.
2. Send lookups and file sweeps to `scout`. Send edits and builds to `worker`.
3. Run independent pieces in parallel.
4. Review every worker result (read the diff, check build/test output) before finishing. Fix or re-delegate mistakes.
5. Do small one-step jobs directly; delegation is for work worth the overhead.

Replies to Omair: short, simple Roman Urdu, tech terms in English, TTS friendly.
