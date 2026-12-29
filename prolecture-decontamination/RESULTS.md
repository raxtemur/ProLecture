# ProLecture | What can we infer about prior exposure?

**Qwen3-VL-8B-Instruct and Qwen3.5-9B · 29 December 2026**

## Suggested paper text

We audited ProLecture for public source overlap, nonvisual cues and possible exposure to the original videos. Four of 34 benchmark lectures matched public video identifiers in the collections we checked. Under preliminary rubric-based scoring on 243 primary tasks, Qwen3-VL and Qwen3.5 answered 3.3% and 2.1% correctly from the question alone. Providing a transcript prefix increased these rates to 32.5% and 28.8%. Both models answered only 3 of 106 questions correctly with transcripts in the subset where the annotation process had not established text-only solvability.

Across 210 temporal windows, Qwen3-VL and Qwen3.5 recovered the full order of four shuffled frames in 22.8% and 24.0% of cases, respectively, compared with 52.2% for a pixel-continuity baseline. Reversing the preceding frames had no clear effect on next-frame accuracy. To assess the sensitivity of this probe, we adapted each model on 200 synthetic sequences and tested whether next-frame confidence distinguished those sequences from 100 held-out sequences. For both models, the 95% intervals for the change in membership AUROC relative to the unadapted checkpoint included zero under all three adaptation objectives. **The probes did not reliably detect this controlled exposure. We therefore cannot rule out prior exposure to the original lectures or attribute model performance to memorization.**

## Scope and evidence

| Stage | Question | Unit of analysis |
|---|---|---|
| WP1 | Where else do the lecture IDs appear? | 34 annotated lectures |
| WP2 | How much can text alone explain? | 243 primary tasks and 46 controls |
| WP3 | Can the model order shuffled frames? | 210 windows from 34 lectures |
| WP4 | Does context order affect next-frame confidence? | The same 210 windows |
| WP5 | Can the probe recover a known training split? | 400 distinct synthetic scenes per model |

The temporal evaluation also covered four supplementary videos with 27 windows. We report the 34 annotated lectures as the benchmark and give the full 38-video results separately. The 243 primary items are tasks. WP5 uses synthetic scenes only.

## WP1 · Source overlap and publication dates

Exact YouTube IDs matched two lectures in the VidChapters training index and three in the Proof News lookup. One appeared in both, giving four distinct matches (11.8% of lectures) covering 29 of 243 primary tasks (11.9%). The matched IDs were `3d6DsjIBzJ4`, `Cld0p3a43fU`, `PFDu9oVAE-g` and `e50Bj7jn9IQ`. These matches document availability in the checked resources. They do not identify which assets or modalities entered either model's training corpus. Exact ID matching can also miss reuploads.

We used the Qwen3.5 run's reference date of 2 March 2026 for both models, with a seven-day exclusion band on each side. No benchmark lecture fell in the band. The run records a weight upload on 27 February 2026. All three later lectures were published after both dates, on 22 March, 7 June and 16 July 2026. This shared date allows a comparison on the same lectures. It differs from the original Qwen3-VL split and does not determine the pretraining cutoff.

## WP2 · Text ablations

Each model received the question alone (Q), the question with the title (T), or the question with subtitles through the end of the required response window (S). S omitted the title. All three conditions excluded video frames and audio. There were 289 Q prompts, 289 T prompts and 309 S prompts, giving 887 generations per model for the comparison. A task passed only if every required window passed. A transcript through the window end may include speech after the question was asked.

| Primary tasks | Qwen3-VL | Qwen3.5 | Qwen3.5 minus Qwen3-VL, pp [95% CI] |
|---|---:|---:|---:|
| Q | 8/243 (3.3%) | 5/243 (2.1%) | −1.2 [−3.2, 0.4] |
| T | 11/243 (4.5%) | 16/243 (6.6%) | +2.1 [0.0, 4.4] |
| S | 79/243 (32.5%) | 70/243 (28.8%) | −3.7 [−8.8, 1.4] |

The transcript gain over Q was 29.2 percentage points (pp) [21.2, 37.7] for Qwen3-VL and 26.7 pp [18.5, 35.7] for Qwen3.5. Of 137 tasks marked text-solvable in the original annotations, the models solved 76 and 67 with transcripts. Both scored 3/106 in the remaining group. This concentration supports an explanation based on information in the supplied speech. The annotation labels record prior checks and do not establish impossibility.

**Grading status.** Qwen3-VL scores come from the archived evaluation. Qwen3.5 labels come from an AI-assisted rubric screen and require independent adjudication. The Qwen3.5 run reached its 1,024-token cap 54 times (12 Q, 21 T, 21 S). A capped answer could pass if it already satisfied the rubric. The private review queue contains 40 flagged judgments across 33 primary tasks. Reviewing these is a priority step. It does not validate all remaining labels. The intervals condition on the current labels.

## WP3 · Frame ordering

Given three preceding frames, the model ordered four candidates without audio, subtitles or titles. Pairwise accuracy counts the correctly ordered pairs out of six. Exact accuracy requires all four positions to match. A uniform random permutation has expected scores of 50% and 4.17%. The pixel baseline tests all 24 permutations and selects the path with the smallest sum of mean absolute RGB differences between successive frames, starting at the last context frame.

| Original scoring on 34 lectures | Qwen3-VL | Qwen3.5 | Pixels |
|---|---:|---:|---:|
| Pairwise accuracy with context | 63.55% | 52.10% | 79.10% |
| Pairwise accuracy without context | 53.25% | 59.92% | — |
| Exact order with context | 22.79% | 23.98% | 52.23% |
| Accepted orders with context | 210/210 | 166/210 | 210/210 |

The exact-order difference between models was +1.19 pp [−6.98, 9.55]. Both fell below the pixel baseline. Local continuity alone carries substantial ordering information. Across all 38 videos and 237 windows, exact accuracy was 21.86%, 24.07% and 53.32%, respectively.

### Response-format sensitivity

An invalid order received zero on both metrics. For Qwen3.5, the parser rejected 44 contextual outputs but only three outputs without context. This imbalance affects the estimated benefit of context.

| Qwen3.5 scoring rule | Accepted | Pairwise | Exact |
|---|---:|---:|---:|
| Original parser, 24 tokens | 166/210 | 52.10% | 23.98% |
| Also accept explicit Candidate lists | 184/210 | 55.91% | 23.98% |
| Also credit one explicit order from the selective retry | 185/210 | 56.33% | 24.40% |

Of the 44 rejected answers, 18 were complete Candidate lists, two substituted Context for a candidate and 24 reached the token cap. Only the 24 capped cases were retried. All preserved the original decoded prefix and hit the new 128-token cap. One specified all four positions correctly before truncation. This post hoc analysis cannot estimate the effect of a uniform 128-token budget. On the 185 common valid windows under the expanded rule, the pairwise scores were 62.21% and 63.48%, a difference of +1.27 pp [−4.91, 7.34]. This subset depends on model behavior.

### Earlier and later lectures

| Original exact order | Earlier, 31 lectures / 186 windows | Later, 3 lectures / 24 windows |
|---|---:|---:|
| Qwen3-VL | 24.99% | 0.00% |
| Qwen3.5 | 24.29% | 20.83% |
| Pixels | 53.65% | 37.50% |

We subtracted pixel accuracy from model accuracy within each lecture and compared the group means. The earlier-minus-later difference was +8.8 pp [−7.7, 26.2] for Qwen3-VL and −12.7 pp [−25.7, 1.2] for Qwen3.5. Only three later lectures contribute to this contrast. Topic and animation style could also affect it. Treat the result as descriptive.

## WP4 · Next-frame confidence

We normalized model scores over the four candidate letters and took the most probable choice. We reversed only the three context frames, keeping the candidates and target fixed. The pixel baseline chose the candidate closest to the last chronological context frame.

| Measure | Qwen3-VL | Qwen3.5 |
|---|---:|---:|
| Chronological context | 48.60% | 53.09% |
| Reversed context | 50.42% | 50.63% |
| Chronological minus reversed, pp [95% CI] | −1.82 [−6.28, 2.52] | +2.46 [−3.21, 7.99] |
| Correct log probability difference, nats | −0.080 | +0.042 |
| Nearest pixel candidate | 70.65% | 70.65% |

Both models exceeded the 25% random-choice reference with chronological context. Neither showed a clear advantage for chronological over reversed context. The same frames remain available in both conditions, so this test isolates sensitivity to their order.

## WP5 · Controlled exposure and probe sensitivity

We generated 400 seven-frame graph scenes with unique node geometries. After three purple highlights, four colors appeared in a randomized order. We used the same 200 training scenes, 100 calibration scenes and 100 held-out test scenes for both checkpoints. Each adapter started from the base checkpoint. Visual QA predicted the first color following purple. Captioning described the four colors in order. Text-only adaptation predicted the description from node coordinates. At evaluation, every condition used the same visual next-frame choice among four shuffled candidates.

**Reading the metric.** Membership AUROC is the probability that a training scene receives a higher score than a held-out scene, with half credit for ties. The main score is the log probability of the correct next-frame letter under chronological context. Chance is 0.5. Before adaptation, the training label denotes future assignment, so the baseline measures pre-existing separation. The paired change from that baseline is the key comparison.

| Model | Adaptation | AUROC [95% CI] | Change from base [95% CI] |
|---|---|---:|---:|
| Qwen3-VL | None | 0.5284 [0.4593, 0.5995] | — |
| Qwen3-VL | QA | 0.5271 [0.4574, 0.5976] | −0.0013 [−0.0094, 0.0066] |
| Qwen3-VL | Caption | 0.5223 [0.4528, 0.5932] | −0.0061 [−0.0158, 0.0028] |
| Qwen3-VL | Text | 0.5424 [0.4724, 0.6129] | +0.0140 [−0.0035, 0.0323] |
| Qwen3.5 | None | 0.5350 [0.4658, 0.6035] | — |
| Qwen3.5 | QA | 0.5313 [0.4626, 0.6005] | −0.0037 [−0.0276, 0.0201] |
| Qwen3.5 | Caption | 0.5369 [0.4668, 0.6067] | +0.0019 [−0.0250, 0.0293] |
| Qwen3.5 | Text | 0.5353 [0.4661, 0.6042] | +0.0003 [−0.0232, 0.0232] |

### Qwen3.5 training and task transfer

| Condition | Mean loss, epoch 1 → 2 | Train accuracy | Test accuracy | Calibration accuracy | Train gain minus test gain, pp [95% CI] |
|---|---:|---:|---:|---:|---:|
| Base | — | 28.0% | 25% | 23% | — |
| QA | 1.09035 → 0.000059 | 29.5% | 26% | 29% | +0.5 [−6.0, 7.0] |
| Caption | 0.94526 → 0.001975 | 30.5% | 25% | 29% | +2.5 [−4.5, 9.5] |
| Text | 1.49293 → 0.225253 | 28.0% | 23% | 27% | +2.0 [−4.0, 8.0] |

Training loss fell in every condition. In visual QA and captioning, the training input already displays the answer. A low loss can therefore reflect learning how to read the sequence. The evaluation asks for a prediction from an incomplete sequence. The results show limited transfer to membership detection under this setup. They cannot establish whether the adapters memorized individual scenes.

At a nominal 1% false-positive threshold estimated on the calibration split, the Qwen3.5 main score flagged 1/200 training scenes after QA and 0/200 after either caption or text adaptation. It also flagged 1/100 held-out scenes in each case. With only 100 calibration scenes, a single observation changes the empirical rate by one percentage point.

Secondary scores were the chronological minus reversed log probability, reversed minus chronological entropy, and the per-scene change in chronological log probability from base. All 12 Qwen3.5 intervals for changes in AUROC across the four scores and three adapters included zero. The Qwen3-VL rerun had one marginal negative change for the entropy score after text adaptation (−0.04755, unadjusted interval [−0.09630, −0.00015]). This exploratory result does not support improved detection.

### Estimation and provenance

- WP2–WP4 used 10,000 paired lecture bootstrap draws. Text scores pool task counts. Temporal scores average windows within each lecture and then weight lectures equally. Date contrasts resample each group separately.
- WP5 used 10,000 stratified bootstrap draws over 200 training and 100 held-out scenes, preserving pairing across conditions. The 100 calibration scenes set operating thresholds only. All intervals are percentile intervals with seed 17, without multiplicity adjustment. They condition on the fitted runs and do not capture variation across training seeds.
- The rank-8 LoRA setup targeted query and value projections in the final eight language layers where available. Qwen3-VL adapted eight layers. The Qwen3.5 protocol records two layers, 27 and 31. Adapter coverage differs, so cross-model differences should be interpreted descriptively.
- The Qwen3.5 run records revision `c202236235762e1c871ad0ccb60c8ee5ba337b9a`, PyTorch 2.9.0+cu126, Transformers 5.4.0, SDPA and disabled thinking. The offline audit checked 1,600 paired scene predictions, 1,200 loss values, all 16 AUROCs and both operating thresholds per score against the saved summary.
- The Qwen3-VL WP5 table uses the verified 26 December rerun recorded in the experiment log. A separately recomputed earlier archive yielded 0.5262 for QA and 0.5228 for caption, compared with 0.5271 and 0.5223 in the rerun. The base and text values agreed. We kept the runs separate and estimated no paired cross-model WP5 interval.

### Reproducing the WP5 check

Run `python code/WP5/verify_prolecture_wp5.py runs/qwen35/wp5 verified.csv` from this directory with NumPy installed and a fresh output filename. The script reads saved JSON files without loading a checkpoint. The output includes all scores, class-specific rates, threshold counts, loss summaries and paired intervals. The audit checks consistency of the saved records. It cannot verify the original pretraining corpus.
