# Commit map

The history of this repository was rewritten on 2026-12-17 to remove personal working notes and to give every commit the same author name. Nothing else changed: each commit keeps its date and message, and the final files are byte-for-byte the same as before.

Commit ids quoted in the documents and stored in the evaluation run files (`code` under `versions`) refer to the history before the rewrite if they are from 2026-12-17. This table maps each old id to the new one. Ids from 2026-12-19 and later (b933b94, f9f2f92, 349ba72, b3aaa06, b72a3bf, b2f06a5 and newer) are ids of this repository as they stand.

| Old id | New id | Date | Subject |
| --- | --- | --- | --- |
| 1128bb7 | 084da54 | 2026-12-17 10:41 | Stage 1: FDIC loader (fetch, cache, store) with count and idempotency checks |
| f8915d8 | b3f583a | 2026-12-17 10:52 | Stage 2: metrics layer (definitions file, validation, query builder) |
| ab82363 | c3e6af9 | 2026-12-17 11:13 | Stage 3: tools, tenant permissions and MCP server |
| ae99f9e | 9664b95 | 2026-12-17 11:28 | Stage 4: hand-written agent loop with the number post-check |
| bb4772d | dc88e6c | 2026-12-17 12:10 | Stage 5: document retrieval with citations |
| afeb79e | f6fec70 | 2026-12-17 12:33 | Stage 6: evaluation harness and release gate |
| 1b7a582 | 00ab919 | 2026-12-17 12:54 | Stage 7: tracing, streamed model calls, and a keyword search fix found from a trace |
| da5d6b5 | 2ae8a71 | 2026-12-17 13:03 | Prompt v4: passage ids only after a document search |
| 39af60f | 34c6c4f | 2026-12-17 13:07 | Keep prompt v3: v4 did not beat it |
| cdf6812 | 080eb30 | 2026-12-17 13:11 | Stage 7: measurements, walkthrough and plan |
| c2c527e | 3f1a88f | 2026-12-17 13:15 | Stage 8: the same loop with LangGraph deciding the next step |
| 8eb87cb | dec6f18 | 2026-12-17 13:22 | Stage 8 results, and the final README, plan and walkthrough |
| 74c1577 | 2e6d1e2 | 2026-12-17 13:42 | Code writes every sentence about a figure; the evaluator reads the answer text |
| 94cd701 | 2abacc5 | 2026-12-17 13:58 | Keep prompt v3 with the new runtime; refuse empty claims; name the id in a rewrite request |
| 8e045fb | 6082aa6 | 2026-12-17 14:06 | Add 25 holdout questions and the new development baseline |
| 6ecebf8 | 96e9ef6 | 2026-12-17 14:09 | Holdout, first run: 22 of 25, gates zero. Fix the two code defects it exposed |
| 2fa5a12 | 544ef1d | 2026-12-17 14:17 | README, plan and walkthrough for the review response; baseline on the fixed code |
| 8966e33 | e45005a | 2026-12-17 14:21 | Check the lines printed under the answer against the tool results too |
| fa7b14b | 7c0300e | 2026-12-17 15:24 | Quote documents instead of paraphrasing; close four evaluator blind spots; add a release minimum |
| b02c98a | 956d775 | 2026-12-17 15:29 | Data safeguards: no total with a missing bank report, one snapshot per tool call, row-level security per tenant |
| d8c9c0a | 8b3bced | 2026-12-17 15:39 | README, plan and walkthrough for the second review; quoting-design baseline |
| 99019aa | 75ba2fe | 2026-12-17 15:58 | Close the third review's six findings: evaluator, change endpoints, load version |
| e554458 | 566f1fe | 2026-12-17 16:27 | Record the third review and the structured-request experiment |
| 380c364 | fdd3b58 | 2026-12-17 17:33 | Fourth review: nine findings fixed, evaluator hardened, H06 kind check |
| 21a2b29 | adde818 | 2026-12-17 17:34 | Record the fourth review: findings, measurements, decisions 26-29 |
| 09fcab6 | 7e6aa42 | 2026-12-17 17:34 | Correct the phrasing counts and what version 2 of the question check was run on |
| 384f358 | 03fc911 | 2026-12-17 18:15 | Mark the row-security tests as database tests; use a documentation address in the local-only test |
| bb68d7c | 8ad4a82 | 2026-12-17 18:15 | Pin dependencies and add offline CI |
| 0a68fad | 6609f3b | 2026-12-17 18:15 | Prepare the documentation for public release |
| 806d80d | 4aa7cf5 | 2026-12-17 18:34 | Create the test scratch folder's parent in a fresh checkout |
| 507dbca | 6190706 | 2026-12-17 18:36 | Record the release evaluations, run from code version 6609f3b |
| b31f52f | 1a0dd98 | 2026-12-17 18:46 | Release review: nine findings fixed, each with a test |
| 02d6ec8 | 0fb4920 | 2026-12-17 18:46 | Database tests never touch what they did not create |
| 8221dd0 | b933b94 | 2026-12-17 18:46 | Document the release review and the owner's decisions |
| 8732304 | c07abd5 | 2026-12-17 19:01 | Record the release-review evaluations, run from code version b933b94 |
