# What data the research paper needs

Two separate problems. The software solves the first. Only you can solve the second.

---

## 1. Take a snapshot before anything changes

A snapshot freezes one experiment so it can still be quoted, checked and re-run
months later, after the raw data has been deleted as the consent promises.

On the server:
```bash
./keysdetc.sh snapshot phaseA-bag
```

It writes `~/keysdetc/exports/phaseA-bag/` containing:

| File | Contains | Personal data? |
|---|---|---|
| `manifest.json` | What was collected, by how many people, which code version, which recording format | No |
| `metrics.json` | Every result: EER per person and pooled, at all three window sizes, each with its confidence interval | No |
| `windows.csv.gz` | One row per window of typing with all 125 feature numbers. **Enough to re-run every analysis without the database.** | Codes only (`P1`…) |
| `database.sql.gz` | The full raw backup | **Yes — delete this first at the end of the pilot** |
| `README.txt` | What each file is | No |

Copy it to your Mac (run this **on the Mac**):
```bash
scp -r hr@172.17.231.72:keysdetc/exports/phaseA-bag ~/Desktop/
```

**Take a snapshot before every change to the recording format or the features.**
A snapshot cannot be taken backwards in time.

### Re-running the analysis later
`windows.csv.gz` is self-contained:
```python
import pandas as pd
df = pd.read_csv("windows.csv.gz")
df = df[df.window_n == 200]
```

---

## 2. What the software cannot collect — you must write it down

These are required by the paper and **no code can produce them**. Without them
the Methods section cannot be written, and most venues will reject the paper.

### 2.1 Consent records
A signed form or saved message from every participant, stating what is recorded,
that it is voluntary, and that they may withdraw. The consent screen inside the
program is **not enough** for a publication.

### 2.2 Approval
A signed letter from management approving the study, or ethics approval through a
university partner. State honestly in the paper which one you have.

### 2.3 Participant facts (one row per person)
Keep this in a spreadsheet, using codes, never names:

| Code | Role | Age band | Years using a computer | Typing style | Keyboard | Hand injury or condition? |
|---|---|---|---|---|---|---|
| P1 | intern | 21–25 | 6 | touch typist | laptop, built-in | no |

`Typing style` matters: touch typist, two-finger, or in between. It explains a lot
of the variation between people.

### 2.4 The code-to-person key
One private list mapping `P1` to a real person. Keep it **separate** from the data
and destroy it when the pilot ends.

### 2.5 The takeover session log
For every impostor test, written down at the time:

| Date | Time start | Time end | Whose laptop | Who really typed | Notes |
|---|---|---|---|---|---|
| 2026-12-10 | 14:30 | 14:40 | P1 | P4 | normal email work |

**Without the exact times, the session is wasted.** The data arrives under the
laptop owner's name, and only these times let it be separated out afterwards.

> ⚠️ A tool to mark those times in the database **does not exist yet**. Until it
> does, an impostor test will be learned as the owner's own typing, which both
> corrupts their model and destroys the test. Ask for the tool before running any
> takeover session.

### 2.6 Vendor quotes
Two written quotes for fingerprint readers and for desk cameras, with dates, for
the cost comparison. Without these the cost section is invented numbers.

---

## 3. If you change the recording format

To compare two recording formats fairly, both arms must come from the **same
people typing the same way**. Otherwise a difference might just be the people.

**The good news: ordered data produces bag results too.** When an agent uploads in
`ordered` format, the server stores both the ordered keystrokes *and* the digraph
records that the bag analysis uses. And the feature extraction ignores record
order by design, proven by `test_order_of_records_never_changes_the_vector`.

So:

| Collected as | Bag analysis possible? | Order-aware analysis possible? |
|---|---|---|
| `bag` | yes | **no — the order is destroyed and cannot be recovered** |
| `ordered` | **yes** | yes |

**Therefore one collection in `ordered` format gives both arms of the comparison,
on identical typing.** Two separate collection periods are not needed, and a
paired comparison needs far fewer participants to show a real difference.

### Before switching, understand what changes
1. **Privacy.** Ordered zones leak text: a dictionary attack recovered 39 of 41
   test words from ordered data, and 0 of 41 from shuffled bags. Participants
   consented to the private version. Switching requires **telling them and asking
   again**. This is an ethical requirement, not paperwork.
2. **Order-aware features do not exist yet.** Today's 125 features all ignore
   order. Showing that order helps means building new features first, otherwise
   both arms produce the identical number.
3. **`ordered` keeps zones, not keys.** It removes the shuffling restriction only.
   Full key identities would be a keylogger and are not recommended.

---

## 4. Checklist before the pilot ends

- [ ] `./keysdetc.sh snapshot <name>` taken, and copied to the Mac
- [ ] Consent form from every participant
- [ ] Approval letter
- [ ] Participant facts spreadsheet
- [ ] Takeover session log, if those tests were run
- [ ] Vendor quotes
- [ ] Code-to-person key stored separately
- [ ] `database.sql.gz` deleted from every copy once the paper's numbers are final
