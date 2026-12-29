# ProLecture | Video exposure audit for Qwen3-VL-8B-Instruct

**Research question.** Could the model answer our questions because it had already encountered the source lectures during training?

We checked where the lectures appear in public indices, measured how much the text reveals, and tested whether Qwen could recover the order of video frames. We then deliberately trained adapters on new examples to see whether our test could identify exposure when we knew it had occurred.

**Finding.** A transcript made many questions answerable without video. A simple pixel comparison recovered more of the temporal order than Qwen did. In the controlled experiment, the detector missed most examples used for training. We therefore cannot confirm or rule out training on any particular lecture.

## Study population

| Unit | Count | Where it enters the analysis |
|---|---:|---|
| Original lecture files | 38 | WP1 inventory and WP3–WP4 sampling |
| Lectures with annotated tasks | 34 | Main population, roughly 14 hours |
| Additional lectures | 4 | Supplemental temporal analysis only |
| Candidate questions | 305 | 16 rejected during validation |
| Validated questions | 289 | 243 primary and 46 question-solvable controls |
| Required response windows | 309 | 263 primary and 46 control windows |
| Clean and edited variants | 10 | Five source families, seven events, 32 paired conditions |
| Synthetic scenes | 400 | Separate calibration experiment in WP5 |

The five source families come from the lecture set. The ten variant files do not add ten independent lectures. The 243 primary questions and the 210 primary temporal windows have different denominators.

## WP1 · Source overlap

We joined local files, annotations and release dates by exact YouTube ID. We compared the 34 annotated lectures with hashed VidChapters split lists and the saved Proof News subtitle search results. The latter cover selected searches and have incomplete coverage.

| Check | Lectures matched |
|---|---:|
| VidChapters training split | 2 |
| Proof News subtitle index | 3 |
| Both | 1 |
| Either | **4 of 34** |

The four matches account for 29 of 243 primary questions. An index match records public availability. It does not establish that Qwen received the video, the subtitles, a captioning example or a question–answer pair.

For the temporal analysis, we used 15 October 2025 as the public release reference, with a seven-day boundary on either side. There were 29 earlier, four later and one boundary lecture. The boundary lecture enters the overall estimate and is excluded from the earlier-versus-later comparison. The earlier WP1 snapshot used a separate 11 October revision date. The temporal groups in `manifests/videos.csv` are authoritative for WP3 and WP4. Neither date identifies the actual training cutoff.

## WP2 · Text-only controls

We removed images and audio. Qwen received the same question in three conditions. Q used the question alone. T supplied the lecture title and question. S supplied the transcript prefix and question, without the title. A subtitle cue was eligible when it ended by the end of the required response window. This gives S access to speech during the window, so it measures information availability by the deadline.

A question earned credit only if every required window passed the rubric. The original annotation flags describe a separate validation exercise. The Qwen grades below are preliminary AI-assisted judgments. New responses require fresh grading.

| Population | Q | T | S |
|---|---:|---:|---:|
| Primary, 243 | 8 (3.3%) | 11 (4.5%) | 79 (32.5%) |
| Of these, 137 marked text-solvable | 8 | 9 | 76 |
| Remaining 106 | 0 | 2 | 3 |
| Separate controls, 46 | 6 | 7 | 26 |

Adding the transcript gained 75 correct answers and lost four, for a net gain of 29.22 percentage points (95% interval 21.22 to 37.72). The title gained six and lost three, for a net gain of 1.23 points (−1.52 to 4.39). In the original Q/S run, 332 of 598 unique prompts reached the 256-token limit. Those prompts were retried with a 1,024-token limit. We retained the other 266 outputs. A lengthy or truncated generation can affect measured accuracy.

## WP3 · Temporal order and visual continuity

For each of 38 videos, the sampler tried eight time bins. FFmpeg decoded short segments at two frames per second and resized them to 512 × 288 pixels with padding. The sampler rejected short, blank or nearly static sequences. It retained 237 of 304 windows, including 210 of 272 from the 34 main lectures.

Each accepted window contains three chronological context frames followed by four shuffled candidates. Qwen ranked the candidates with context, ranked them without context, and selected the first candidate in a separate prompt. This produced 711 responses. Both invalid outputs occurred outside the primary sample. The scoring code assigns zero to an invalid answer.

**Pixel baseline.** We downsampled each frame to 64 × 36 RGB values by averaging 8 × 8 blocks. For each of the 24 candidate orders, we summed the mean absolute differences along the path from the final context frame through the four candidates. The lowest-cost path predicts the order. The first-frame baseline independently picks the candidate closest to the final context frame. Neither calculation uses a trained model.

| Method | Correct pairs | Entire order correct | First frame correct |
|---|---:|---:|---:|
| Uniform random choice | 50.0% | 4.17% | 25.0% |
| Qwen without context | 53.2% | 15.0% | — |
| Qwen with context | 63.5% | 22.8% | 48.6% |
| Pixel comparison | 79.1% | 52.2% | 70.7% |

There are six pairwise comparisons per four-frame order. We averaged windows within each lecture and weighted lectures equally. Context improved pairwise accuracy by 10.3 percentage points (95% interval 4.4 to 16.5). The strong pixel baseline shows how much information is available from local visual continuity alone.

| Exact order | Earlier, 29 lectures | Later, 4 lectures | Earlier minus later |
|---|---:|---:|---:|
| Qwen | 25.2% | 0.0% | +25.2 points |
| Pixel baseline | 53.9% | 28.1% | +25.8 points |

For the four later lectures, the pixel method solved 0/7, 2/8, 3/8 and 4/8 windows. The four lecture percentages average to 28.125%. The two methods show similar date gaps. Subtracting the pixel gap from the model gap gives roughly −0.5 points using unrounded values, with a wide interval of −23.2 to +21.5. The comparison is exploratory.

**Paired edits.** A separate video-only probe compared 32 clean/edited pairs. Qwen answered both variants correctly in 27 pairs. Four edited responses reproduced the original value and one was ambiguous. Repeated questions share seven underlying events. Returning the original value can reflect mathematical expectations, so these cases warrant review without assigning membership labels.

## WP4 · Confidence under reversed context

We kept the candidates and their labels fixed and reversed the three context frames. For the first-frame task we normalized next-token logits over A, B, C and D. The primary confidence contrast is the log probability of the correct letter in natural order minus its log probability in reversed order.

| Metric | Natural | Reversed | Contrast and 95% interval |
|---|---:|---:|---:|
| First-frame accuracy | 48.6% | 50.4% | −1.8 points [−6.3, +2.5] |
| Mean log probability of the correct answer | −2.511 | −2.431 | −0.080 [−0.277, +0.104] |
| Mean entropy over the four letters | 0.389 | 0.398 | +0.009 [−0.029, +0.054] |

The entropy contrast uses reversed minus natural. Qwen switched its choice in 45 of 210 windows. All three intervals include zero. Reversing the context also changes which frame immediately precedes the candidates, limiting interpretation as a memory test.

## WP5 · Controlled exposure with LoRA

We generated 400 graph scenes with randomized node positions and highlight orders. The fixed split allocated 200 scenes to adapter training, 100 to threshold calibration and 100 to held-out evaluation. All adapters started from the same frozen Qwen checkpoint. Each used rank-eight LoRA updates to the query and value projections in the final eight language layers for two epochs.

Video QA learned to name the first color. Captioning learned to describe the color order. The text-only control received graph coordinates and predicted the description. At evaluation, every condition selected a candidate letter from shuffled visual alternatives. The difference between the training and test formats limits how sensitive this probe can be.

We used the natural-order log probability of the correct letter as the primary score. Higher scores predict exposure. AUROC measures how often an exposed example outranks a held-out example, with ties contributing half. Thresholds targeted a 5% false-positive rate on the calibration split.

| Condition | AUROC [95% interval] | Flagged training examples | False positives on held-out examples |
|---|---:|---:|---:|
| Frozen base, nominal split | 0.528 [0.459, 0.599] | 8/200 | 6/100 |
| Video QA | 0.526 [0.456, 0.597] | 7/200 | 6/100 |
| Captioning | 0.523 [0.453, 0.593] | 12/200 | 6/100 |
| Text-only | 0.542 [0.472, 0.613] | 5/200 | 4/100 |

For Video QA, exposure was known for 200 examples and the detector missed 193. The frozen base had no adapter exposure. Its nominal split measures chance differences between the same sets of scenes. This calibration gives no basis for classifying individual real lectures as seen or unseen.

## Reproducibility and interpretation

We used 10,000 bootstrap resamples with seed 17. WP2 resamples whole lectures while retaining the task-level denominator. WP3 and WP4 resample lecture averages. WP5 resamples training and held-out examples separately, using the same draws across compared models. The WP5 intervals condition on fixed adapters and exclude variation from retraining.

The offline replay checks stored responses and scores. The separate media check validates video files and decoded RGB arrays. A fresh GPU run can vary with software versions and decoding. See [README.md](README.md) for entry points and [media/README.md](media/README.md) for the frame layout.

**Conclusion for the paper.** Report the text controls, the pixel baseline and the controlled exposure experiment together. The results quantify shortcuts and the limited sensitivity of the membership test. The training history of the individual source videos remains unknown.
