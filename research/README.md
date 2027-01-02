# KeySDetc legacy research review

This directory documents the historical fixed-prompt/position-versus-zone experiments. The selected
current V3 implementation is the consent-based plaintext keylogger in the Windows tray supervisor;
the browser exercise and PromptLab material here are compatibility/reference work, not the normal
collection path.

## Follow-up with all models on matched trials

The [11-model benchmark](paired_results.txt) uses the actual 125-feature zone extractor. The original smaller feature comparisons below answer a different question. With the project installed and the CMU data downloaded, run `python research/paired.py build/cmu/cmu.csv`. Compare the saved output with [the complete report](paired_results.txt). The original C# programs remain offline. The [controlled study service](../deploy/study/README.md) performs the same calculations. The legacy fixed-prompt compatibility path can use the C# keylogger executable and Python `study-submit`; the normal V3 path is the local plaintext keylogger and has no scoring pipeline yet.

| Holds | Current scaled zone HTER | Scaled position 19 HTER | Scaled side contrast 22 HTER | Fusion HTER |
|---:|---:|---:|---:|---:|
| 50 | 17.23% | 13.24% | 13.65% | 13.95% |
| 100 | 16.53% | 12.51% | 12.73% | 13.20% |
| 200 | 13.25% | 13.40% | 12.77% | 12.36% |

At 100 holds, positions and pair intervals improved HTER by 4.02 percentage points versus the zone model. At 200 the difference was +0.15 points, with a paired 95% interval of −2.59 to +3.25. The narrower comparison holding pair statistics fixed below produced smaller differences. The two main models differ in granularity, feature selection and handling of the final hold. This experiment cannot ascribe their entire difference to access to individual characters.

The [Reddit discussion of rolls and alternation](https://www.reddit.com/r/KeyboardLayouts/comments/18qhtbn/) suggested testing same-side versus opposite-side pairs. [Dhakal et al.](https://userinterfaces.aalto.fi/136Mkeystrokes/resources/chi-18-analysis.pdf) examined rollover and hand alternation in a large typing study. We added differences in press intervals, flight times and overlap frequency to the 19-feature score. The paired intervals for the change included zero at all sizes. These exploratory analyses do not establish equivalence. A future study should set a tolerable gap before testing and use a [paired equivalence analysis](https://pmc.ncbi.nlm.nih.gov/articles/PMC5502906/).

**Recommendation. Keep scaled Manhattan as the benchmark and keep the existing zone data format.** Test whether individual positions add value after accounting for timing between presses. Restrict that experiment to a separate, voluntary, fixed-prompt task. The present evidence gives little reason to change what the workstation collects.

The initial review below covers revision `3024ab2` before the manuscript edits. The numerical experiment uses public CMU data. The office pilot figures come from [the manuscript](../paper/main.tex). No company database was used for the benchmark.

## Local C# exercise and expanded timing study

Open `build\PromptLab.exe`, choose **Start exercise** and type **play music** five times on an English keyboard. The space is a target. No Enter is needed. Each target occurs once per round, so position identifies the prescribed character. Repeated key presses during a hold are ignored. An incorrect target restarts the round.

[PromptLab](PromptLab.cs) has no text input field. It handles only in-window events while the exercise is running. It compares input with predefined targets, keeps durations in memory and clears the displayed results and trial state on deactivation, Escape or Stop. It has no global hook, clipboard reader, file output or connection to the server. It does not control any other installed agent. Use a separate lab session with the existing agent paused to isolate the exercise. Never enter a personal secret as a prompt.

[TimingFeatures.cs](TimingFeatures.cs) computes 36 measurements per block of repetitions. The first 19 comprise ten median holds by target and nine median press-to-press intervals by adjacent pair. The additional 17 are nine median release-to-next-press times, the overall median and interquartile range for all three timing types, overlap fraction and fraction of press intervals above 500 ms. Negative release-to-press gaps indicate overlap. No interval crosses a round boundary.

The app shows descriptive measurements only. Its English phrase differs from the public CMU prompt. Profiles must stay specific to their exercise. The [extended benchmark](cmu_rich_results.txt) compares the 19 and 36 feature sets on the same public data. In this exploratory comparison the 19-feature scaled model had lower held-out average error at 50, 100 and 200 holds. Flight is derived from press interval minus hold, so giving each measure equal weight can emphasize correlated signals. This experiment does not isolate the effect of any one added feature.

| Holds | 19 features | 36 features | Difference in percentage points, paired 95% interval |
|---:|---:|---:|---:|
| 50 | 13.24% | 16.42% | +3.18 (+0.94 to +5.30) |
| 100 | 12.51% | 15.70% | +3.19 (+0.51 to +5.94) |
| 200 | 13.40% | 16.01% | +2.61 (−0.12 to +5.47) |

Build and test locally from the repository root. The last command needs the public CSV described below. The form tests call the exercise logic with synthetic targets without generating system input.

```powershell
New-Item -ItemType Directory -Force -Path build
$compiler = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
& $compiler /target:winexe /out:build\PromptLab.exe research\PromptLab.cs research\TimingFeatures.cs
& $compiler /main:PromptLabTests /out:build\PromptLabTests.exe research\PromptLab.cs research\TimingFeatures.cs research\PromptLabTests.cs
.\build\PromptLabTests.exe
python research/test_cmu_study.py -v
python research/cmu_study.py build/cmu/cmu.csv --rich
```

## What changed accuracy?

I compared two decisions separately. First, should we combine hold times by keyboard zone or retain each position of a fixed exercise? Second, should we average standardized differences directly or apply a logarithm to each first? Each comparison uses identical participants, training sessions and trials.

The table shows **held-out half total error rate** (HTER), the average of false acceptance and false rejection rates with thresholds chosen before testing. Lower is better. All four columns use the paper's scaled Manhattan formula.

| Holds per window | Zone holds | Position holds | Zone holds + press intervals | Position holds + press intervals |
|---:|---:|---:|---:|---:|
| 50 | 17.94% | 16.10% | 14.64% | 13.86% |
| 100 | 17.61% | 16.51% | 13.12% | 12.89% |
| 200 | 18.22% | 17.70% | 12.99% | 13.43% |

At 50 holds, using positions alone reduced error by 1.84 percentage points (paired 95% interval for position minus zone, −3.28 to −0.31). At 100 and 200 holds the intervals included zero.

I added the press-interval comparison after inspecting the first results. In this exploratory follow-up, the two right-hand columns use the **same** zone-pair press intervals. The estimated effects of retaining positions were −0.78, −0.23 and +0.44 percentage points respectively. All three intervals included zero. These results leave room for a small benefit or harm. The log variant had a higher observed HTER in every matched comparison. [Full results](cmu_results.txt) include both formulas, trial counts and uncertainty intervals.

At 100 holds with intervals, positions lowered false acceptance from 7.41% to 6.18% but raised false rejection from 18.82% to 19.61%. An employer would need to decide which errors matter most before choosing a threshold.

### Interpretation and limits

The [CMU benchmark](https://www.cs.cmu.edu/~keystroke/) covers 51 typists repeating a single prescribed prompt, 50 times per session for eight sessions. Each position stands for one particular key in one particular context. The test cannot separate identity of the key from its position or neighboring keys. The grouping treats the capital R timing as one R-position hold and assumes QWERTY. Neither arbitrary text nor a takeover is tested.

This is a new experiment on that dataset. The official CMU protocol, the company's free-text pilot and the browser exercise all use different features or trials. **Do not combine their error rates.** The repository already includes press intervals, overlap, pauses and other statistics. Its 15-conditional-feature rule does not apply to these small, dense fixed-prompt vectors.

### Reproduce on Windows

From the repository root with Python 3.11 and the .NET Framework C# compiler, use the [original CMU CSV](https://www.cs.cmu.edu/~keystroke/DSL-StrongPasswordData.csv). The script verifies the file digest. No Python dependencies are needed.

```powershell
New-Item -ItemType Directory -Force -Path build/cmu
curl.exe -fsSL https://www.cs.cmu.edu/~keystroke/DSL-StrongPasswordData.csv -o build/cmu/cmu.csv
python research/test_cmu_study.py -v
python research/cmu_study.py build/cmu/cmu.csv
```

1. [Python](cmu_study.py) extracts the ten hold durations per repetition, excluding Return. It groups 5, 10 or 20 repetitions within one session and drops incomplete tails. This leaves 20, 10 or 4 test windows per person. Each feature is a window median. The follow-up adds eight zone-pair medians derived from the nine successive press intervals.
2. Python compiles [the C# batch scorer](DwellScores.cs) into a temporary directory. Its standard input contains a numeric participant index, phase and window statistics. C# trains on sessions 1–4 and returns both distances per trial to Python through a local pipe. It has no keyboard, file logging, database or network service. Only group results are printed by the Python command.
3. Each account is compared with its owner's windows and every other participant's windows. Python finds a pooled threshold per configuration on sessions 5–6, minimizing the gap between false acceptance and false rejection. Equal scores move together. That threshold stays fixed for sessions 7–8. Test EER is a separate descriptive sweep on the test set.
4. The intervals use 2,000 paired participant bootstrap draws with seed 2026. Each identity is weighted in both roles. Self-comparisons remain genuine. The intervals condition on fitted profiles and thresholds and omit uncertainty from retraining or new prompts. They are exploratory and unadjusted for multiple comparisons.

## Manuscript and implementation review

The score is a reasonable baseline. For each feature, let μ be the owner's training mean and a the mean absolute deviation about μ. Compute d = |x − μ| / a. Average d over usable features. The alternative in [compare.py](../src/keysdetc/analysis/compare.py) averages ln(1 + d). Both are distances. A probability interpretation would require separate calibration.

[Killourhy and Maxion](https://www.cs.cmu.edu/~keystroke/KillourhyMaxion09.pdf) found scaled Manhattan competitive in a repeated-password study. [Ayotte and colleagues](https://arxiv.org/abs/2006.09337) found information in both individual and paired timings for free text. Their distribution-based ITAD approach is a useful future comparison if enough enrolment data exist. Neither publication establishes the best method for this office.

| Issue | Action before submission |
|---|---|
| Main table reports seven participants and 195 genuine windows at N = 200. The six participant rows sum to 143. | Rebuild both tables from the same frozen snapshot. Reconcile the 52-window difference and the seventh participant without guessing their results. |
| Paper describes median imputation. [Baseline code](../src/keysdetc/common/manhattan.py) skips missing features, requires five training observations and excludes zero spread. | Describe the actual rule. Report the fraction of windows skipped for having fewer than 15 usable conditional features, by trial type. |
| Paper calls the window size keystrokes. [Dataset loader](../src/keysdetc/analysis/dataset.py) counts digraph records grouped by account, local day, category and layout. | Label N in records. A bag loses event order. Window counts cannot establish exact wall-clock detection latency. |
| [Evaluation](../src/keysdetc/analysis/evaluate.py) uses 70% of days for training, a ten-window minimum and a test-set EER sweep. [Export](../src/keysdetc/analysis/export.py) reuses a pooled EER threshold for takeover analysis. | Separate proposed enrolment and per-person thresholds from measured procedures. Use disjoint chronological enrolment, calibration and final test sessions. Keep takeover data out of all tuning. |
| The reported interval uses a simple normal approximation with the genuine-window count. A participant contributes many interdependent trials. | Show participant counts and leave-one-participant-out sensitivity. Recompute paired uncertainty by participant, retaining session structure. Seven participants give limited precision. See [NIST on uncertainty in ROC analysis](https://www.nist.gov/publications/measures-uncertainties-and-significance-test-operational-roc-analysis). |
| The paper proposes exponentially smoothed risk with α = 0.3. The comparison measures individual windows. | Benchmark smoothing separately on chronological sessions. Freeze the initial risk, reset rules and threshold. Include misses, time to detection, alerts per active user-day and the delay added by uploads. [Continuous authentication evaluation](https://sciencegatepub.com/books/gcsr/gcsr_vol2/GCSR_Vol2_Ch3.pdf) explains why window error alone is insufficient. |

The paper's EER values of 19.7%, 13.2% and 7.2% for 50, 100 and 200 records are pilot estimates. They do not establish a 92.8% probability of identifying a takeover. Remove illustrative ROC curves and unmeasured classifier results from the empirical results until real measurements are available.

## Corrected C# method description

**Purpose.** The submitted program polls Windows for keyboard state. It attempts to append selected input to a local text file. The pasted class ends inside a switch statement.

**Windows API.** `GetAsyncKeyState` takes a Windows virtual-key code. The numeric range in the loop does not represent ASCII text. According to [Microsoft](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getasynckeystate), the recent-press indicator is unreliable. The value −32767 is not a dependable marker of a new press.

**Measurement.** The excerpt supplies no paired press and release timestamps. It cannot estimate hold time, the elapsed time between two presses or the interval from one release to the next press. The continuous loop and repeated file operations also introduce scheduling variability. Recording text creates an unnecessary exposure of unrelated input.

**Replacement for the experiment.** Use existing, prescribed-task duration measurements. For each window, compute median hold times under both grouping rules and evaluate each against the same enrolment sessions. No typed text is needed. The formatted C# implementation is in [DwellScores.cs](DwellScores.cs).

## Server and volunteer rollout

1. **Existing study.** Keep the current agent unchanged. The existing `keysdetc-analyze compare --out comparisons` command can run against an approved, read-only study source. It compares scaled and log scoring on shuffled zones. It cannot recover individual keys. The default [API setup](../src/keysdetc/server/app.py) uses [NullScorer](../src/keysdetc/server/scoring.py). A successful health check does not demonstrate live scoring.
2. **Separate volunteer exercise.** The [existing alphabet page](../individual-keys.html) measures only the displayed exercise while focused and keeps results local. Its three-round gap is a demonstration. A verification study needs multiple days and other-typist trials. Use fresh consent, a fixed public prompt, a visible start and stop, a withdrawal option and a retention limit. Keep results separate from employee records. Do not distribute a background text recorder.
3. **Future deployment.** For a study page, share a versioned internal link with volunteers. For an optional signed desktop exercise, IT can offer it for self-installation through [Company Portal](https://learn.microsoft.com/en-us/intune/user-help/apps/manage-apps-company-portal-website). Test a small group first and retain the earlier release for rollback. A scoring-only change requires no workstation update.
4. **Decision rule.** Before the next trial, agree on a tolerable alert rate and the minimum useful gain. Compare detection delay and missed takeovers at that same alert rate on untouched sessions. Record model version, prompt version, window size, calibration rule, coverage and aggregate metrics. Keep experimental scores out of employee decisions.
