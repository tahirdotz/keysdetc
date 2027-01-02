# KeySDetc: methods, research, improvements, novelty and policy

A plain-language companion to the [paper](../paper/main.tex), the [explainer](../paper/explainer.tex)
and the [research notes](../research/README.md). Written 1 January 2027 after testing every version
on Windows (see [WINDOWS_TESTING.md](WINDOWS_TESTING.md)). This is not legal advice. §7 lists the
laws to take to a lawyer.

## 1. The idea in one paragraph

Everyone types with a personal rhythm: how long each key stays down and how quickly the next key
follows. KeySDetc learns each consenting employee's rhythm in the background, in every
application. It raises a risk score when the rhythm in their logged-in session stops looking like
them, for example when a colleague uses an unlocked bank terminal. V1/V2 do this **without
recording what was typed**: each key becomes one of 15 coarse keyboard zones, and the order of
keystrokes is destroyed before anything is saved. The selected V3 experiment is a separate,
explicitly disclosed plaintext keylogger and has a higher privacy risk.

## 2. The three versions

| | V1: zone baseline | V2: log-scaled baseline | V3: plaintext keylogger |
|---|---|---|---|
| **Question** | Can shuffled zone timings tell people apart? | Does damping outliers help? | What does an explicitly consented local keylogger expose, and can it support a separate rhythm experiment? |
| **Data** | Free text, all day, all apps. Shuffled zone digraphs from the supervisor. | Exactly the V1 data (no new collection) | Translated plaintext and foreground process name in local `keystrokes.log`; not uploaded by V1 |
| **Features** | 125 zone statistics per window of 50/100/200 records | same 125 | No V3 model is implemented yet; the log is the collection artifact for the chosen experiment |
| **Score** | mean of \|x − μ\| / MAD over usable features | mean of log(1 + \|x − μ\| / MAD) | 11 models side by side: zones, zones_log, holds10, compact19, rich36, sides22 (each also _log), fusion |
| **Decision** | pooled EER threshold (research), risk smoothing planned | same | No decision rule yet |
| **Code** | `agent/`, `server/`, `common/features.py`, `common/manhattan.py` | `LogManhattanModel`, `analysis/compare.py` | `native/keyslog/KeysLog.cs`, consent text, packaging |
| **Status** | Pilot: 7 people, EER 11.8% / 6.8% / 4.3% at 50/100/200 records (README) | Worse than V1 in 23 of 24 matched CMU comparisons; legacy result | Collection implemented; analysis and a common comparison protocol remain |

## 3. Every technique, briefly: what it does and how

**Timing measurements**
- **Hold (dwell) time.** From pressing a key to releasing it. Per-person, fairly stable.
- **Down-down (DD).** From pressing one key to pressing the next. Mostly typing speed.
- **Up-down (UD, flight).** DD minus hold. Negative when you press the next key before releasing the last ("rollover"), a strong personal trait.
- **Digraph record.** One row per pair of consecutive keys: `(zone_a, zone_b, hold_a, DD)`. No absolute times, and no value shared between rows, so rows cannot be chained back together.

**Privacy representation (V1/V2)**
- **Zones.** 15 physical areas (left/right × top/home/bottom row, digits, numpad, space, backspace, enter, the two shifts, other modifiers, punctuation), taken from the scan code so they work in English and Bangla layouts.
- **Shuffled bag.** Records from several bursts of one app category and layout pool until there are at least 64, then get shuffled with a cryptographic RNG. Ordered zone data leaks words: 73.5% of English words have a unique zone pattern, and a dictionary attack recovers 39 of 41 words. Shuffling 64+ records leaves more than 10^20 possible orders.
- **Bursts.** Typing split at pauses over 1.5 s. Bursts under 15 keys are dropped.
- **What is never recorded.** Password fields (UI Automation `IsPassword`, fail-closed), login/OTP window titles, password managers, remote desktops, shortcuts and pastes, injected (software) keystrokes.

Those exclusions describe V1/V2 only. The V3 plaintext keylogger intentionally records translated
text, including password fields, and the foreground process name in a local unencrypted file.

**Features (the 125-number vector)**
- **Median and IQR.** The typical value and its spread, robust to outliers. A statistic needs at least 3 samples (median) or 5 (IQR), otherwise it is NaN ("not measured", never zero).
- **Blocks.** Hold per zone, DD per transition class (same hand, hand alternation, to/from space, backspace, shift, digit, punctuation), DD for 49 zone pairs, 7 global stats (including overlap rate and pause rate) and zone shares.
- **Windows.** Exactly N = 50/100/200 records. A window never crosses a person, app category, layout or local day.
- **Order invariance.** Every statistic works on an unordered set, which is why shuffling costs no accuracy. A test enforces this.

**Scoring**
- **Scaled Manhattan (V1).** For each feature, how many "typical deviations" (MAD) the new window is from the person's training mean, averaged. Simple, fast and explainable. It was among the best detectors in Killourhy and Maxion's 2009 benchmark.
- **Log-scaled Manhattan (V2).** The same, but each distance d becomes log(1 + d), so one wild feature counts less. A log applied *after* averaging would change nothing, because EER only depends on rank order.
- **Evidence rules.** A feature counts only if at least 5 training windows measured it with non-zero spread. A window is judged only if at least 15 conditional (zone-dependent) features are present.
- **Legacy position models.** The fixed-prompt `holds10`/`compact19`/`rich36`/`sides22`/`fusion`
  models remain available for historical benchmark reproduction, but they are not the selected V3 path.

**Evaluation**
- **FAR / FRR.** The share of impostors accepted and of owners rejected at a threshold.
- **EER.** The rate where FAR = FRR. One number for comparing detectors, but not an operating point.
- **HTER.** (FAR + FRR) / 2 at a threshold fixed *before* testing. More honest than test-set EER.
  The legacy fixed-prompt benchmark reports it; the selected V3 keylogger has no score yet.
- **Chronological split.** Train on a person's earliest 70% of days, test on later days. Same-sitting windows are near-duplicates, so a random split would flatter the result.
- **Zero-effort vs real impostor.** Other people's normal typing versus a colleague actually typing on the owner's laptop. The `takeover` command labels the real ones and keeps them out of training.
- **Paired bootstrap.** Resample participants (not windows) 2,000 times to get a confidence interval for the *difference* between two models on identical trials.
- **Risk smoothing (planned).** Exponentially weighted risk, risk = 0.3·score + 0.7·previous, so one odd window does not raise an alarm.

**Engineering and security**
- **WH_KEYBOARD_LL hook.** A Windows callback for every key event system-wide. It only timestamps and queues five integers. The worker thread does everything else.
- **UI Automation.** Asks Windows whether the focused control is a password box, every 250 ms and after Tab/Enter.
- **DPAPI + AES-256-GCM.** The local buffer is encrypted. Its key is wrapped by Windows for this user account only.
- **One-time enrollment codes.** Each laptop registers with a personal code that expires in 7 days and is stored as a hash. Device tokens are stored as SHA-256 hashes.

## 4. Related research

Links are given where they were checked. For the rest, search the title on Google Scholar and check
venue, pages and DOI before citing, as `paper/references.bib` already warns.

**Foundations**
| Paper | Why it matters here |
|---|---|
| Gaines, Lisowski, Press, Shapiro, *Authentication by Keystroke Timing: Some Preliminary Results*, RAND R-2526-NSF, 1980 | First study of typing rhythm as identity |
| Joyce and Gupta, *Identity Authentication Based on Keystroke Latencies*, CACM 33(2), 1990 | Classic latency-based verifier |
| Monrose and Rubin, *Keystroke Dynamics as a Biometric for Authentication*, Future Generation Computer Systems 16(4), 2000 | Early free and fixed text comparison |
| Monrose, Reiter, Wetzel, *Password Hardening Based on Keystroke Dynamics*, ACM CCS 1999 | Timing combined with a secret; template protection idea |
| Bergadano, Gunetti, Picardi, *User Authentication Through Keystroke Dynamics*, ACM TISSEC 5(4), 2002 | Relative-order ("R") distance |
| Gunetti and Picardi, *Keystroke Analysis of Free Text*, ACM TISSEC 8(3), 2005 | The reference free-text method (R and A measures) |
| Peacock, Ke, Wilkerson, *Typing Patterns: A Key to User Identification*, IEEE Security & Privacy 2(5), 2004 | Accessible overview |
| Teh, Teoh, Yue, *A Survey of Keystroke Dynamics Biometrics*, 2013; Banerjee and Woodard, 2012; Pisani and Lorena, *A Systematic Review on Keystroke Dynamics*, 2013 | Surveys (the first two are cited in the paper) |

**Detectors and the V1/V2 baseline**
| Paper | Why it matters here |
|---|---|
| Killourhy and Maxion, [*Comparing Anomaly-Detection Algorithms for Keystroke Dynamics*](https://www.cs.cmu.edu/~keystroke/KillourhyMaxion09.pdf), DSN 2009, and the [CMU dataset](https://www.cs.cmu.edu/~keystroke/) | Source of scaled Manhattan (EER 9.6% on CMU) and of the legacy fixed-prompt benchmark data |
| Killourhy and Maxion, *Why Did My Detector Do That?! Predicting Keystroke-Dynamics Error Rates*, RAID 2010 | Which factors (typist, practice, features) change error rates |
| Zhong, Deng, Jain, *Keystroke Dynamics for User Authentication*, CVPR Workshops 2012 | A distance mixing Mahalanobis and Manhattan that beat scaled Manhattan on CMU: a direct V1 upgrade to try |
| Hosseinzadeh and Krishnan, *Gaussian Mixture Modeling of Keystroke Patterns*, IEEE TSMC-C 38(6), 2008 | Distribution-based alternative |
| Araújo et al., *User Authentication Through Typing Biometrics Features*, IEEE TSP 53(2), 2005 | Which timing features help |
| Monaco and Tappert, *The Partially Observable Hidden Markov Model and Its Application to Keystroke Dynamics*, Pattern Recognition 76, 2018 | Probabilistic free-text model |
| Jain, Nandakumar, Ross, *Score Normalization in Multimodal Biometric Systems*, Pattern Recognition 38(12), 2005 | Normalizing scores before fusion and for per-user thresholds |

**Free text and continuous authentication (V1's setting)**
| Paper | Why it matters here |
|---|---|
| Shepherd, *Continuous Authentication by Analysis of Keyboard Typing Characteristics*, 1995 | Early continuous authentication |
| Messerman et al., *Continuous and Non-intrusive Identity Verification … Based on Free-Text Keystroke Dynamics*, IJCB 2011 | Real-time free-text verification |
| Ahmed and Traore, *Biometric Recognition Based on Free-Text Keystroke Dynamics*, IEEE Trans. Cybernetics 44(4), 2014 | Neural approach that predicts missing digraphs |
| Bours, *Continuous Keystroke Dynamics: A Different Perspective Towards Biometric Evaluation*, Information Security Technical Report 17, 2012; Mondal and Bours, Neurocomputing 230, 2017 | Trust model and ANGA/ANIA metrics (actions before an impostor is locked out): the right metric for the planned risk score |
| Ayotte, Banavar, Hou, Schuckers, [*Fast Free-Text Authentication via Instance-Based Keystroke Dynamics*](https://arxiv.org/abs/2006.09337), IEEE TBIOM 2(4), 2020 | ITAD: EER 9.7% with 100-200 digraphs. The strongest next baseline for V1 |
| Huang, Hou, Schuckers, *A Practical Evaluation of Free-Text Keystroke Dynamics*, ISBA 2017; Murphy et al., *Shared Dataset on Natural Human-Computer Interaction…*, IJCB 2017 (Clarkson II) | Realistic free-text datasets to benchmark V1 on public data |
| Sun, Ceker, Upadhyaya, *Shared Keystroke Dataset for Continuous Authentication*, WIFS 2016 (Buffalo) | Another public free-text set |
| Dhakal et al., [*Observations on Typing from 136 Million Keystrokes*](https://userinterfaces.aalto.fi/136Mkeystrokes/resources/chi-18-analysis.pdf), CHI 2018 | Rollover and hand alternation at scale: the basis for sides22 |
| Acien et al., *TypeNet: Deep Learning Keystroke Biometrics*, IEEE TBIOM, 2022 | Deep embeddings trained on 100k+ people: a possible phase-4 model |
| Stragapede et al., *KVC: Keystroke Verification Challenge*, IEEE Access 2024 | Public benchmark with fairness metrics |
| Usman and Shah, *Strengthening E-Banking Security Using Keystroke Dynamics*, 2013; Altwaijry, *… The Influence of Typing Language*, 2023 | Banking setting; language effects (already cited) |

**Evaluation methodology**
| Paper | Why it matters here |
|---|---|
| Eberz et al., *Evaluating Behavioral Biometrics for Continuous Authentication: Challenges and Metrics*, AsiaCCS 2017 | Pitfalls: EER hides systematic per-user errors |
| Sugrim et al., *Robust Performance Metrics for Authentication Systems*, NDSS 2019 | Why EER alone misleads |
| Bolle, Ratha, Pankanti, *Error Analysis of Pattern Recognition Systems: The Subsets Bootstrap*, CVIU 93(1), 2004 | Resample by person, as the legacy benchmark already does |
| Lakens, *Equivalence Tests*, 2017 (cited) | How to show zones are "good enough", not just "not significantly worse" |
| ISO/IEC 19795-1, *Biometric Performance Testing and Reporting* | The standard for reporting FAR/FRR, failure-to-enrol and similar |

**Attacks and privacy of timing data**
| Paper | Why it matters here |
|---|---|
| Song, Wagner, Tian, *Timing Analysis of Keystrokes and Timing Attacks on SSH*, USENIX Security 2001 | Inter-key timings leak passwords. This is why bags and password exclusion matter. |
| Monaco, *SoK: Keylogging Side Channels*, IEEE S&P 2018 | Survey of what timings reveal |
| Tey, Gupta, Gao, *I Can Be You: Questioning the Use of Keystroke Dynamics as Biometrics*, NDSS 2013 | Trained imitators beat detectors: test with motivated impostors, not only zero-effort ones |
| Stefan, Shu, Yao, *Robustness of Keystroke-Dynamics Based Biometrics Against Synthetic Forgeries*, Computers & Security 31(1), 2012; Serwadda and Phoha, ACM TISSEC 16(2), 2013 | Synthetic and statistical attacks. The agent already drops injected keys. |
| Monaco and Tappert, *Obfuscating Keystroke Time Intervals to Avoid Identification and Impersonation*, arXiv 2016 | Timing noise and quantization as a privacy defence |
| Epp, Lippold, Mandryk, *Identifying Emotional States Using Keystroke Dynamics*, CHI 2011; Giancardo et al., *Computer Keyboard Interaction as an Indicator of Early Parkinson's Disease*, Scientific Reports 6, 2016; Brizan et al., IJHCS 82, 2015 | Hold times can reveal emotion, health and demographics. This is a purpose-limitation duty (§7). |
| [*Privacy-Preserving Continuous Authentication Using Behavioral Biometrics*](https://link.springer.com/article/10.1007/s10207-023-00721-y), Int. J. Information Security, 2023; [*A Generic Privacy-Preserving Protocol for Keystroke Dynamics-Based Continuous Authentication*](https://arxiv.org/abs/2209.06557), 2022 | Cryptographic approaches: the server never sees features (homomorphic encryption) |
| [*Key Classification: A New Approach in Free Text Keystroke Authentication System*](https://www.researchgate.net/publication/252032660_Key_Classification_A_New_Approach_in_Free_Text_Keystroke_Authentication_System) | Groups keys into 8 keyboard sections: the closest prior art to zones |

## 5. How to make it better (highest value first)

**Evaluation (cheap, and it decides everything else)**
1. **More people before more models.** Seven participants give wide intervals, and impostor pairs grow with the square of headcount. Aim for 30 or more.
2. **Freeze a protocol before looking.** Separate enrolment, calibration and test days, a pre-agreed alert budget (for example 1 false alert per user per week) and an equivalence margin for "zones are good enough" (Lakens).
3. **Measure the live behaviour, not only window EER.** Time to detection, ANGA/ANIA (Bours), alerts per user-day and missed takeovers, on untouched sessions with real impostors.
4. **Benchmark V1 on public free-text data** (Clarkson II, Buffalo) by mapping keys to zones. That gives reviewers a comparable number without new collection.

**Models (scoring only, so no workstation update)**

5. **Per-user thresholds and score normalization** (z-norm against a cohort). A pooled threshold is unfair to very consistent or very variable typists.
6. **Better distances.** Zhong-Deng-Jain mixed distance, per-feature weights learned from training spread, ITAD-style per-digraph tail densities on the raw bag (no windows needed), and one-class SVM or Isolation Forest as phase-4 candidates. V2's log was worse in 23 of 24 matched CMU comparisons (the exception, 0.12 points, is noise), so drop it or replace it with a robust alternative such as a trimmed mean of distances.
7. **Fusion of complementary scores** after normalization. The legacy fixed-prompt fusion arm hints at a gain at 200 holds.
8. **Adaptation.** Update the profile slowly with confidently genuine windows to follow drift (new keyboard, injury), and never with windows near the threshold.

**Privacy and data quality (agent changes, needs consent review)**

9. **Cap pool age.** Discard a partially filled 64-record pool after about 10 minutes, or on pause, lock or idle. Today a pool can hold the owner's typing from before an impostor test plus the impostor's typing after it. The chunk is then dated before the test and is not marked, which contaminates training. It also ties a chunk to a tighter time span.
10. **Terminal password prompts.** V1 still excludes only what its UI Automation and title filters can
    identify. V3 intentionally records translated plaintext, including terminal and password prompts,
    in the local log. Keep that V3 path local-only, explicitly consented, paused for other users, and
    covered by a fixed retention deadline.
11. **Quantize timings** (for example to 5 ms) before upload. This costs little accuracy and blunts health and emotion inference and cross-dataset linking (Monaco and Tappert).
12. **Retention limit.** Delete raw digraphs once the model is trained, or after N days. Keep only feature vectors.

**Engineering**

13. **Native hook helper.** A Python hook shares the GIL with the worker. Under load, Windows can silently drop hooks that take over ~300 ms (the rehook timer is the current mitigation). A tiny C/Rust helper that forwards timestamps over a pipe removes that risk.
14. **Signed build via IT** (Intune / Company Portal), with the hash allow-listed in Defender (§7).
15. **Legacy fixed-prompt benchmark.** Several phrases and several days per volunteer, supervised impostors told to imitate, and the cutoff rule fixed in advance (today about 2 false alarms per 11 genuine blocks by design).

## 6. Is this unique?

**The concept is not new.** Keystroke-dynamics authentication dates to 1980. Continuous
free-text verification has been studied since the 1990s. Banks already buy behavioural biometrics
(BioCatch, BehavioSec/LexisNexis, TypingDNA, Plurilock), mostly for customer web sessions and
some workforce products.

**What is distinctive**, and could carry an applied or workshop paper if the evaluation is strengthened:
1. **Privacy by construction with a measured leak.** Physical zones plus order-destroying shuffled digraph bags, and a quantified text-recovery attack before and after (73.5% of words unique → nothing recovered). We found grouping of keys into keyboard sections (Key Classification paper) and cryptographic privacy protocols. We did not find a published scheme that destroys order and *measures* the residual text leak.
2. **A paired privacy-versus-accuracy benchmark.** The same trials are scored at zone and position granularity with paired, participant-level intervals. It puts a number on what it costs *not* to record key identities.
3. **Setting.** Bank staff workstations in Bangladesh, English plus Bangla IMEs (Avro and Bijoy detection), and insider takeover as the threat.

Novelty is incremental, not foundational. For a patent, ask a patent attorney to run a proper
prior-art search. For a paper, lead with the privacy-versus-accuracy question (as the current
title does) rather than "a new authentication method".

## 7. Policy, law and security

### Laws and rules that apply

| Rule | What it means here | Practical answer |
|---|---|---|
| **Bangladesh Personal Data Protection Ordinance 2025** (approved Oct 2025, gazetted Nov 2025, per [Daily Star](https://www.thedailystar.net/tech-startup/news/bangladeshs-personal-data-protection-ordinance-2025-key-takeaways-4015401) and [Dhaka Tribune](https://www.dhakatribune.com/bangladesh/393590/bangladesh-government-approves-personal-data)) | Biometric data is sensitive. It needs explicit, specific consent. Sending it abroad needs approval. | Keep consent explicit and versioned (it is). Keep the server in Bangladesh. Have counsel confirm the employment-related grounds against the full text. |
| **Bangladesh Bank ICT Security Guideline v4.0** (cited in the paper) | Bank IT controls, change management and vendor rules | Go through the bank's ICT security and change process before any rollout beyond volunteers |
| **GDPR**, if any EU data subjects or an EU entity: Art. 4(14) and Art. 9 | "Behavioural characteristics … which allow or confirm unique identification" are biometric data, a special category. Employee consent is often not "freely given". | DPIA (Art. 35). Legal basis beyond consent. Strict purpose limitation. |
| **CCPA/CPRA** (California) | "Keystroke patterns or rhythms" are named in the definition of biometric information | Notice at collection and limits on use, if ever used there |
| **EU AI Act** | Biometric *verification* (confirming a claimed identity) is carved out of the high-risk biometric category. But Art. 5(1)(f) **bans inferring emotions in the workplace** ([FPF](https://fpf.org/blog/red-lines-under-eu-ai-act-unpacking-the-prohibition-of-emotion-recognition-in-the-workplace-and-education-institutions/)). | Never add stress, emotion, fatigue or health inference, even though the data could support it (Epp 2011, Giancardo 2016) |
| **Employment and monitoring norms** | A global keyboard hook on staff PCs is workplace monitoring, whatever it stores | Keep it voluntary with no detriment for declining. Use outcomes only as a prompt ("Is this you?"), never for discipline without human review. The consent text already says this. |

### Platform and vendor policies

- **Antivirus/EDR.** An unsigned executable that installs `WH_KEYBOARD_LL` matches keylogger heuristics, so Defender or the bank's EDR may quarantine it. *Workaround:* sign with the bank's code-signing certificate (`build.ps1 -CertThumbprint`), have IT allow-list the file hash, deploy through Intune / Company Portal, and keep the visible tray icon and consent window. Never hide the process.
- **GitHub Acceptable Use.** Dual-use research code is allowed. Keep the repository private, describe it as a consent-based research tool (the README does), keep the tray visible, and never ship a silent mode.
- **Microsoft APIs.** Low-level hooks and UI Automation are documented, supported APIs. The agent uses them read-only and calls `CallNextHookEx`, so it never blocks or alters input.

### Security findings in this repository

| Finding | Risk | Status |
|---|---|---|
| V3: after a renewed training link, the operator was blocked from issuing the next link for up to 24 h | Study stalls | **Fixed in this branch**, with a regression test |
| Remote-control clients (AnyDesk, TeamViewer, RustDesk, VNC, `msrdc.exe`) were not excluded, unlike `mstsc.exe` | Timings of typing sent to another machine, including its login screen | **Fixed in this branch** (`categories.yaml`) |
| Window-title filter missed "verification code", "security code", 2FA, PIN and Bangla login/password/OTP titles | Timings from OTP pages recorded | **Fixed in this branch** (UI Automation remains the first check) |
| `deploy/keysdetc-backup.tar.gpg` holds the TLS private key and deployment environment, encrypted with a passphrase, **in git history** | If the passphrase leaks or is weak, the key is exposed forever. History cannot be un-pushed safely. | Recommend: move it to a password manager or secret store, rotate the server certificate and admin key, and delete the file from the repo going forward |
| V3 intentionally records plaintext, including terminal/password prompts, in `keystrokes.log` | A local plaintext keylogger can expose secrets and personal data | Keep V3 local-only, require explicit consent, pause when another person uses the PC, set a retention deadline, and never treat V3 text as production authentication input |
| Pools can straddle a takeover or midnight (§5 item 9) | Impostor typing can leak into owner training; a chunk can be dated to the previous day | Recommend: pool age cap |
| `make-cert` creates a self-signed certificate with `CA:TRUE` | If `key.pem` leaks, the holder can mint certificates that agents pinning `cert.pem` will trust | Recommend: a leaf certificate with `CA:FALSE`, or an internal CA |
| One shared admin API key, server exposed on `0.0.0.0:8443` | Anyone with the key has full access | Recommend: firewall to the office subnet, per-admin keys, rotation |
| Internal IP and account names in `docs/SETUP_GUIDE.md` and `deploy/hr-server` | Fine while private | Scrub before any public release |

### If you want to go further on privacy
- **Score on the device.** Keep the profile on the laptop and send only a risk number. Raw timings never leave the PC.
- **Cryptographic scoring** (homomorphic encryption, as in the 2022/2023 papers above), if the server must not see features.
- **Publish a data card** listing exactly what is stored (`keysdetc-agent dump` shows V1 data; the V3 log is plaintext) and the retention period.
