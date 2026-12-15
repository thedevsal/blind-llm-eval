# blind-llm-eval

[![ci](https://github.com/thedevsal/blind-llm-eval/actions/workflows/ci.yml/badge.svg)](https://github.com/thedevsal/blind-llm-eval/actions/workflows/ci.yml)

A small toolkit for evaluating language models honestly. It does not run models or judge
answers by itself; it makes the *process* around grading hard to fool, including fooling
yourself.

| problem | what the toolkit does |
|---|---|
| graders favour the answer they know is "the new one" | **blind A/B sheets**: X and Y in random order per item, items shuffled, the mapping in a separate key |
| the key gets "corrected" after seeing results | the sheet carries a **sha256 commitment** to the key; an edited or swapped key is refused |
| peeking at half-graded results | the key **stays sealed** until every item is graded |
| "better on average" hides broken answers | grade **against production**: any item where today's answer wins is a regression, and the gate fails |
| the exam becomes the training set | **held-out exams** are sealed once; the tuning loop refuses their ids; each exam is taken **once**, by all candidates together |
| one grader's taste becomes the truth | **inter-rater agreement** (percent, Cohen's and Fleiss' kappa) on the blind choices, before any reveal |
| 11/12 looks like 92% | every score comes with a **95% interval** (Wilson; paired bootstrap for differences; sign test for A/B) |
| answer keys in spreadsheets | a **static, single-file labeling page** for people to build keys and grade sheets |

No dependencies beyond the Python standard library.

## Quick start

```bash
pip install -e ".[dev]"
bash demo/run_demo.sh        # fake model, fake raters, bundled 12 + 12 items; fully offline
```

The demo's full output is [docs/demo-output.txt](docs/demo-output.txt); CI checks it byte for byte.

## Workflow

```mermaid
flowchart LR
    subgraph tuning [tuning loop: data/tune.jsonl]
        G[grade vs key] --> D[diff: fixed / broken / still failing]
        D -->|fix only failing cases| G
    end
    subgraph blind [blind A/B vs production]
        M[blind make<br/>sheet + sealed key] --> R[raters grade X/Y<br/>labeler page]
        R --> K[agreement]
        K --> V[reveal<br/>commitment check]
        V --> GATE{regressions<br/>vs production}
    end
    subgraph held [held-out exam]
        S[exam seal] --> T[exam take<br/>all candidates, once]
    end
    tuning --> blind --> held
```

### Blind A/B against production

```bash
blindeval blind make --prompts data/tune.jsonl --a prod.jsonl --label-a production \
                     --b cand.jsonl --label-b candidate --sheet sheet.json --key key.json
# give sheet.json to the raters (labeler/index.html, or any tool that writes {id, choice, rater})
blindeval agreement --sheet sheet.json grades-ana.jsonl grades-ben.jsonl
blindeval blind reveal --sheet sheet.json --key key.json --grades grades-ana.jsonl --baseline A
```

From the demo, with a candidate that is better overall:

```text
$ blindeval agreement --sheet <w>/sheet.json <w>/r1.jsonl <w>/r2.jsonl
2 raters x 12 items (choices compared blind, before any reveal)
  all agree on 58.3% of items
  Cohen's kappa 0.286 (fair)
  Fleiss' kappa 0.255 (fair)
  disagreements to discuss before trusting the key: t01, t03, t05, t06, t12

$ blindeval blind reveal ... --grades <w>/r1.jsonl --baseline A
  A v1-production: 0 wins   B v2-candidate: 4 wins   ties: 8
  v2-candidate wins 100.0% of decided items, 95% CI [51.0%, 100.0%], sign test p = 0.125
GATE PASS: 0 regressions <= allowed 0

$ blindeval blind reveal ... --grades <w>/r2.jsonl --baseline A
  regressions: t01, t03, t05, t06
GATE FAIL: 4 regressions > allowed 0. Winning on average does not excuse breaking answers that work today.
```

The answer key says the truth is in between: the candidate broke exactly one item, `t05`.
Rater 1 missed it; rater 2 caught it plus three false alarms. Both kinds of error sit in the
agreement step's disagreement list, which is why that list is resolved *before* anyone reveals.

### Held-out exams

```bash
blindeval exam seal heldout.jsonl --lock heldout.lock
blindeval grade --key tune.jsonl answers.jsonl --lock heldout.lock   # tuning: refuses held-out ids
blindeval exam take --lock heldout.lock --exam heldout.jsonl --log exams.log v1=a.jsonl v2=b.jsonl
```

```text
held-out exam heldout.jsonl (sha256 b80b746861588af8), all candidates in one take:
  v1            9/12 =  75.0%, 95% CI [46.8%, 91.1%]
  v2           11/12 =  91.7%, 95% CI [64.6%, 98.5%]
  v2 - v1: +16.7 points, paired bootstrap 95% CI [-16.7, +50.0]
  the interval includes 0: this exam cannot tell the two apart
```

A second take is refused (exit 2). `--retake` exists, and stamps the report `RETAKE` so nobody
mistakes it for held-out evidence. Editing the exam file after sealing is refused too.

### The labeling page

[labeler/index.html](labeler/index.html) is one static file: open it from disk, no server, no
network (its Content-Security-Policy forbids any request). Load a `sheet.json` to grade it with
keys `1` `2` `3`, or a prompts `.jsonl` to write accepted answers and a match type for each item.
Work is kept in the browser's localStorage while you go, and **Download** writes the grades or the
key as JSONL. Answers are shown with `textContent`, never as HTML.

Key files are JSONL: `{"id", "prompt", "accept": [...], "match": "exact" | "contains" | "number"}`.
Answer files: `{"id", "answer"}`. Grade files: `{"id", "choice": "X" | "Y" | "tie", "rater"}`.

## Lessons

These come from evaluating a small fine-tuned model over several rounds.

- **Scores against your own key inflate.** The person who tunes the model and writes the key
  shares its blind spots: the key accepts the phrasings they expect and the model learns them.
  The first honest number usually arrives when someone else writes the key and grades blind.
- **Better on average is not ready.** A candidate can win most comparisons and still break
  answers users rely on today. Gate on regressions against production, not on the mean.
- **Held-out means held out.** Once you have looked at an exam's results and changed something,
  that exam is part of your tuning. Take it once, with every candidate in the same take, and
  write a new one for the next round.
- **Fix only the failing cases.** Each round, `diff` the graded runs: work on `still_failing`,
  and treat anything in `broken` as a failure of the round, even if the total went up.
- **Two failed rounds means redesign.** If two rounds of targeted fixes do not pass, the
  approach is wrong, not the details. Stop patching and change the design (data, prompt
  format, model size) instead of running a third round, and keep the exam's difficulty fixed
  while you do.
- **Small exams are wide.** 12 items cannot separate 75% from 92%. Report the interval and
  let it decide how many items the next exam needs.

## Limits

Matching is deliberately simple (exact, contains, single number); free-form answers need
human raters through the blind sheet. The fake model and fake raters exist only to make the
demo and tests reproducible offline. Fixed `--seed` values are for demos and tests: real sheets
should be made without one.

## License

MIT
