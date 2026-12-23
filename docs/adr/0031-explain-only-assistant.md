# ADR 0031: The explain-only assistant is a set of fixed explanation cards

**Status:** Proposed (2026-12-23). The direction (explain-only, ADR first, family members first) is approved; this design is to be reviewed at the mid-2027 gate. Nothing is built before then.

## Context

Family members see figures they cannot always read. An assistant may help, on strict terms: it explains what a number means, where it comes from and how fresh it is. It never forecasts, ranks, suggests trades or puts a model's view next to a price. Every answer names the screen number it explains, the same question gets the same text for everyone, and it works in plain German.

The reason for the strictness: in a controlled study on prediction markets (arXiv 2612.25213, N = 331), AI advice made people abstain much less and, on the whole, do worse, and warnings did not undo it. That is not a study of long-term investors, but it is enough to keep advice out.

What exists today:

- `frontend/src/lib/glossary.ts`: about 110 term definitions, shown by `GlossaryTooltip`. `glossaryLocal.ts` gives only a handful of them German and plain wording, at three levels (beginner, informed, expert).
- Per-card help lines in `lib/i18n.ts` (for example under total value and gain) and the member help page `FamilyHelp.tsx`.
- `foundation/finagent/explainer_agent.py` asks an LLM to judge an expense and return a recommendation. It is not a basis for this and must not be reused.

The gap: the glossary explains a **term**, not **this number on this screen**, with its inputs, source and date.

## Decision

### 1. No language model, no chat box

An explanation is a fixed, reviewed text with slots for figures the screen already shows. It is opened from a "What is this?" button on the number. There is no free-text question.

A model adds nothing here: the figures are computed by the app, and the meaning of each is a few sentences written once. A model would bring answers that vary between runs, wrong statements delivered confidently, a way to be asked for advice, and a dependency on the LLM host. Fixed texts meet the "same text for everyone" rule by construction.

### 2. One card, four parts

1. **What it is** (at the member's level).
2. **How it is worked out**, with their own figures.
3. **Where the figures come from** (bank sync, entered by hand, market price).
4. **How current it is.** If the date is not known, the card says so and never guesses.

The card's heading repeats the screen's card title and the value shown, which is the citation. Example (gain, German):

> **Gewinn: +1.234,00 €**
> Das ist der heutige Wert Ihrer Anlagen minus das, was Sie dafür bezahlt haben.
> Heute 11.234,00 € − bezahlt 10.000,00 € = 1.234,00 €. Guthaben auf dem Konto zählt nicht mit.
> Stückzahlen von Ihrer Bank, Kaufpreise wie dort gemeldet.
> Bankabruf: 21.06.2027. Kursdatum: nicht bekannt.

(Figures invented.)

### 3. Scope of the first version

| Step | Screen | Numbers |
|---|---|---|
| 1 | Family overview | total value, amount paid in, gain (including "not known"), cash, split by type |
| 2 | Family risk | downturn figures, worded only as "would have", never "will" |
| 3 | Family payouts | next payout, 12-month figure, stated as an estimate built from past dividends |

Not covered: the watchlist and "My mix" (a price or a target next to a text invites reading it as a view), Discover, the desk, paper books and anything forecasting. Owner screens come only after step 1 has been tried with family members.

### 4. How it is built

- `frontend/src/lib/explain/`: one entry per number, keyed like `overview.gain`, with German and English templates. Each entry is a pure function of the response its own card already loaded. No fetch, no model, no stored answers.
- Meaning sentences come from `glossaryLocal.ts` where a term exists. Glossary bodies that judge ("higher is better", ">1 is good") are not reused.
- One backend addition: an optional price date per position in `GET /api/portfolio/wealth`. Today synced positions carry the time of the bank sync, which is not the date of the price, and hand-entered ones carry neither. Until the field exists the card says "not known".

### 5. Keeping members apart

The cards read only what the screen has already loaded through endpoints scoped to the signed-in user and guarded by `foundation/family.py`. Nothing is sent to a model, nothing is stored or cached on the server, and no endpoint is added. One test signs out and in as a second member and checks that no earlier figure is shown. If explanations ever move to the server, they go through the family allow-list with its own test.

### 6. Proving it never advises

- A test renders every entry in both languages, for each level and data case (gain, loss, unknown, empty), into one reviewed snapshot. The whole set of possible texts is finite and visible in a diff.
- A banned-phrase test in German and English (buy, sell, should, recommend, expect, likely; kaufen, verkaufen, sollten, empfehlen, erwarten, voraussichtlich), with a short reviewed list of allowed phrases such as "keine Anlageberatung".
- A test that `lib/explain/` imports no API client, and that the same input gives the same text.
- Every explain button has an entry in both languages, and the value in the heading equals the value on the card.

Word lists cannot catch every nudge, so the snapshot is also read by a person before each release that changes it.

### 7. When to drop it

- Family members, asked after using step 1, cannot say in their own words what a figure means, and one rewrite does not fix it.
- A number cannot be explained without judging it: drop that card, not the rule.
- At the one-year review (December 2027 or the next after release) nobody remembers using it: remove it. No usage tracking is added for this; ask.

## Consequences

- It is not a conversational assistant. Questions the cards do not foresee stay unanswered; the help page and the owner remain the fallback.
- Every new explained number costs a template in two languages.
- If testers keep asking typed questions that existing cards answer, a later ADR may let the local model **choose** a card. It would still write no text.

## Alternatives considered

- **Chat on the local model over the user's figures.** Rejected: it cannot guarantee identical or advice-free answers, and testing can only sample it.
- **Model-written explanations, generated once and reviewed.** Same result as fixed texts with more steps.
- **Extending glossary tooltips only.** Cheapest, but gives no inputs, source or date for the number in front of the reader.
