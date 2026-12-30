# Feature definition — version `v1`

This is the contract between what the agent collects and what the models learn.
It is implemented in [`src/keysdetc/common/features.py`](../src/keysdetc/common/features.py)
and pinned by [`tests/analysis/golden_features.json`](../tests/analysis/golden_features.json).

**If you change any number produced here, bump `FEATURE_VERSION`.** Stored
vectors and trained models carry that version, and comparing across versions is
meaningless. The golden test fails on purpose when output changes, so the change
has to be deliberate.

---

## 1. Input

One **digraph record** per pair of consecutive keystrokes:

| Field | Meaning |
|---|---|
| `zone_a` | zone of the first key (0–14, see below) |
| `zone_b` | zone of the second key |
| `dwell_a_ns` | how long the first key was held: `up(a) − down(a)` |
| `dd_ns` | press-to-press time: `down(b) − down(a)` |

A third quantity is derived, never stored: **`ud = dd − dwell_a`**, the flight
time from releasing the first key to pressing the second. It is negative when the
keys overlap, which is normal for fast typists and is itself a personal trait.

**Record order is never used.** Every statistic below is computed over an
unordered collection. This is what lets the agent shuffle records before upload
without losing accuracy, and `test_order_of_records_never_changes_the_vector`
enforces it. If that test ever fails, the privacy argument in the paper no longer
holds and must be re-made.

### Zones

15 zones, assigned from the **physical** key position, so they do not depend on
the keyboard language:

`L_TOP` `L_HOME` `L_BOTTOM` `R_TOP` `R_HOME` `R_BOTTOM` `DIGIT_TOP`
`DIGIT_NUMPAD` `SPACE` `BACKSPACE_DELETE` `ENTER` `SHIFT_L` `SHIFT_R`
`MODIFIER_OTHER` `PUNCT_OTHER`

---

## 2. Windows

A **window** is exactly *N* consecutive records, with *N* ∈ {50, 100, 200}. A
short tail is discarded, so every window carries the same weight of evidence.

A window never crosses a boundary of **person**, **application category**,
**keyboard layout**, or **local day**. The day boundary matters for evaluation:
the split trains on a person's early days and tests on later ones, and a window
straddling midnight would land on both sides.

---

## 3. The vector: 125 features, in this order

All times are in **milliseconds**. Rates are fractions in 0–1.

| Index | Block | Count | What each one is |
|---|---|---|---|
| 0–14 | `dwell_med.<ZONE>` | 15 | median hold time of keys in that zone |
| 15–29 | `dwell_iqr.<ZONE>` | 15 | interquartile range of the same |
| 30–41 | `dd_med.<CLASS>` | 12 | median press-to-press time for a transition class |
| 42–53 | `dd_iqr.<CLASS>` | 12 | interquartile range of the same |
| 54–102 | `pair_med.<A>><B>` | 49 | median press-to-press time for one zone pair (7×7) |
| 103–109 | global | 7 | see below |
| 110–124 | `zone_share.<ZONE>` | 15 | fraction of records whose **first** key is in that zone |

**Indices 0–102 are *conditional*:** they exist only if the window actually
touched that zone, class or pair. Indices 103–124 are produced for any non-empty
window. The detector counts these separately — see §5.

### Transition classes (indices 30–53)

These are **overlapping views**, not a partition: a record can belong to several.

| Class | Records it covers |
|---|---|
| `LL`, `RR` | both keys on the same hand (left/right letter zones) |
| `LR`, `RL` | hand alternation |
| `SAME_ZONE` | `zone_a == zone_b` |
| `TO_SPACE`, `FROM_SPACE` | word boundaries |
| `TO_BACKSPACE`, `FROM_BACKSPACE` | corrections |
| `SHIFT` | either key is a Shift |
| `DIGIT` | either key is a digit (top row or numpad) |
| `PUNCT` | either key is `PUNCT_OTHER` |

### Zone pairs (indices 54–102)

Only the 7 common zones (`L_TOP` `L_HOME` `L_BOTTOM` `R_TOP` `R_HOME`
`R_BOTTOM` `SPACE`), giving 7×7 = 49 ordered pairs. Every other pair is too rare
to measure inside a single window.

### Global statistics (indices 103–109)

| Name | Meaning |
|---|---|
| `all_dwell_med`, `all_dwell_iqr` | hold time over all records |
| `all_dd_med`, `all_dd_iqr` | press-to-press time over all records |
| `all_ud_med` | median flight time (may be negative) |
| `overlap_rate` | fraction of records with `ud < 0` — how much the typist rolls keys together |
| `pause_rate` | fraction of records with `dd > 500 ms` — thinking rather than typing |

---

## 4. Missing values

A statistic is produced **only** when it has enough samples:

| Statistic | Minimum samples |
|---|---|
| any median | 3 |
| any IQR | 5 |

Otherwise the entry is **NaN**, and NaN means *not measured*, never *zero*.
`zone_share` and the two rates are NaN only for an empty window.

Quartiles use `statistics.quantiles(..., n=4, method="inclusive")`, so the IQR is
`Q3 − Q1` with linear interpolation. This matches NumPy's default, which matters
if anyone re-implements the extraction.

**Known bias:** `zone_share` counts `zone_a` only, so the final keystroke of each
burst is never counted. With 50+ records per window the effect is under 2% and it
applies identically to everyone, so it does not favour or disadvantage any user.

---

## 5. How the baseline uses this

The scaled Manhattan detector
([`manhattan.py`](../src/keysdetc/common/manhattan.py)) stores a mean and a mean
absolute deviation per feature from the enrolment windows, then scores a new
window as the average number of deviations it sits away:

```
s(x) = (1/|F|) · Σ_{i∈F} |x_i − mean_i| / mad_i
```

`F` is the set of features that are **both** measurable in this window and were
measurable during enrolment. Missing features are skipped, not imputed, so a
sparse window loses confidence rather than gaining a fabricated value.

Two guards:

- A feature is usable only if at least **5** enrolment windows measured it and
  its deviation is non-zero. A constant feature carries no evidence and would
  divide by zero.
- A window is scored only if at least **15 conditional** features (indices 0–102)
  survive. Counting all features instead would be a trap: the 22 always-present
  ones alone would make a window of one repeated key look well-evidenced.

---

## 6. Changing this file

1. Edit `common/features.py`.
2. Bump `FEATURE_VERSION`.
3. Regenerate the golden file:
   `keysdetc-analyze golden tests/analysis/golden_features.json`
4. Update the table above.
5. Retrain every model: old ones are not comparable.
