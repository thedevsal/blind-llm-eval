# blind-llm-eval

[![ci](https://github.com/thedevsal/blind-llm-eval/actions/workflows/ci.yml/badge.svg)](https://github.com/thedevsal/blind-llm-eval/actions/workflows/ci.yml)

A Python toolkit, `blindeval`, that makes the process around grading language models hard to
fool, for anyone who tunes a model and has to decide whether the new version is ready.

## Why it matters

Scores inflate when the person tuning the model also writes the key, grades knowing which answer
is new, or reruns the same exam. The toolkit does not run models or judge answers; it seals,
blinds and gates the steps where people fool themselves. Standard library only.

## Quick start

```bash
pip install -e ".[dev]"
bash demo/run_demo.sh        # fake model, fake raters, bundled 12 + 12 items; fully offline
blindeval blind make --prompts data/tune.jsonl --a prod.jsonl --label-a production \
                     --b cand.jsonl --label-b candidate --sheet sheet.json --key key.json
blindeval agreement --sheet sheet.json grades-ana.jsonl grades-ben.jsonl
blindeval blind reveal --sheet sheet.json --key key.json --grades grades-ana.jsonl --baseline A
blindeval exam seal heldout.jsonl --lock heldout.lock
blindeval exam take --lock heldout.lock --exam heldout.jsonl --log exams.log v1=a.jsonl v2=b.jsonl
```

Raters grade with [labeler/index.html](labeler/index.html): one static file, opened from disk,
whose Content-Security-Policy forbids any network request.

## How it works

| problem | what the toolkit does |
|---|---|
| graders favour the answer they know is new | blind A/B sheets: X and Y in random order per item, the mapping in a separate key |
| the key gets "corrected" after seeing results | the sheet carries a sha256 commitment to the key; an edited key is refused |
| peeking at half-graded results | the key stays sealed until every item is graded |
| "better on average" hides broken answers | any item where production wins is a regression, and the gate fails |
| the exam becomes the training set | held-out exams are sealed; tuning refuses their ids; each exam is taken once, by all candidates together |
| one grader's taste becomes the truth | agreement (percent, Cohen's and Fleiss' kappa) on the blind choices, before any reveal |
| 11/12 looks like 92% | every score has a 95% interval (Wilson; paired bootstrap for differences; sign test for A/B) |

## Results

From the demo (full output: [docs/demo-output.txt](docs/demo-output.txt), checked byte for byte
by CI). A candidate that is better overall, compared blind against production by two raters:

| step | result |
|---|---|
| agreement, 2 raters x 12 items | 58.3% agree; Cohen's kappa 0.286, Fleiss' kappa 0.255 (fair); 5 items to discuss |
| reveal with rater 1 | candidate wins 4 of 4 decided items, 95% CI [51.0%, 100.0%], sign test p = 0.125; GATE PASS |
| reveal with rater 2 | 4 regressions; GATE FAIL |
| held-out exam, both versions in one take | v1 9/12 (75.0%), v2 11/12 (91.7%); difference +16.7 points, 95% CI [-16.7, +50.0] |
| second take of the same exam | refused (exit 2) |

The key says the truth is in between: the candidate broke exactly one item. Rater 1 missed it;
rater 2 caught it plus three false alarms. Both errors are in the agreement step's list of items
to discuss, which is why that list is resolved before anyone reveals. The exam interval includes
0, so 12 items cannot tell the two versions apart.

Tests: 25 pass.

## What I learned

These come from evaluating a small fine-tuned model over several rounds.

- Scores against your own key inflate. The first honest number usually arrives when someone else
  writes the key and grades blind.
- Better on average is not ready. Gate on regressions against production, not on the mean.
- Once you have seen an exam's results and changed something, that exam is part of your tuning.
  Take it once, with every candidate, and write a new one for the next round.
- If two rounds of targeted fixes do not pass, change the design instead of running a third, and
  keep the exam's difficulty fixed while you do.

## Limits

Matching is deliberately simple (exact, contains, single number); free-form answers need human
raters through the blind sheet. The fake model and raters exist only to make the demo and tests
reproducible. Fixed `--seed` values are for demos and tests; real sheets should be made without one.

## License

MIT
