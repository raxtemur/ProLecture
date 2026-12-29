# ProLecture · Video exposure audit

This folder contains WP1–WP5 for Qwen3-VL-8B-Instruct and Qwen3.5-9B. Start with [RESULTS.md](RESULTS.md) for the paired comparison, calibration results and limitations. [METHODS.md](METHODS.md) describes the original Qwen3-VL study and its earlier date split.

## Quick start without weights or private data

Run from this directory on Linux with Python 3.12. Install FFmpeg for the decoding tests.

```bash
python -m pip install -r requirements.txt
python run.py summary
python tools/preflight.py
```

The public checks exercise the manifest counts, scoring, synthetic split and cache handling. The package excludes the lab data, raw answers, checkpoints and videos. An ID match alone cannot establish training membership.

## Qwen3.5-9B

Use a separate environment for Transformers 5.4.0 with `requirements-qwen35.txt`. The two model environments require different Transformers versions. The following commands assume local weights for the pinned revision and an A100-class BF16 GPU for inference. Only the explicit `--download` option permits fetching weights.

| Command | Inputs and output |
|---|---|
| `python qwen35_probe.py audit` | Check private WP2/WP3 archives, MP4s and decoded frames without loading weights |
| `python qwen35_probe.py smoke` | Run one later video window and a sample of text prompts |
| `python qwen35_probe.py all` | Run WP2 and WP3–WP4 on all study data. Grade WP2 separately |
| `python qwen35_probe.py retry` | Supplementary retry for truncated ranking answers only, using the same output directory as the video run |
| `python qwen35_probe.py wp5` | Train synthetic adapters and evaluate all four modes. This stage requires no original videos or private archives |

Use `--model PATH` for a local model. By default the first four commands write to `runs/qwen35/` and WP5 writes to `runs/qwen35/wp5/`. Use a fresh `--out` when the code changes. Reuse an existing output only under the same protocol. The shared LoRA implementation now handles hybrid attention and extends multimodal type IDs across answer tokens. The Qwen3.5 WP5 and retry entry points consolidate earlier terminal commands. The saved metrics predate this packaging. The new GPU launchers still need a fresh hardware check.

### Recompute from saved outputs

Use `requirements-analysis.txt` for pandas-based analyses. The verification command needs only NumPy. Its output CSV must be new.

```bash
python code/WP5/verify_prolecture_wp5.py runs/qwen35/wp5 runs/wp5_verified.csv
python tools/compare_prolecture.py runs/qwen35 runs/paired
python code/WP3/score_wp3_retry.py runs/retry_inputs runs/retry_analysis
```

The second command requires the six Qwen3-VL and Qwen3.5 temporal CSV/JSON exports and a separately graded `WP2_Qwen35_review.csv`. The graded file includes primary and control task IDs, annotations, review flags and paired binary grades. The last command requires the two ranking-window CSVs and Qwen3.5 video CSV from the original run plus the audit and retry CSVs from `wp3_rank_128/`. It verifies the recorded 44 rejected answers and 24 capped responses. If these counts differ, investigate before comparing with the archived result. Neither analysis assigns new rubric grades.

The `reference/` folder includes the original Qwen3-VL aggregate files, the Qwen3.5 WP5 table, the paired comparison and the WP3 retry analysis. WP2 grades remain provisional. The main WP3 metrics use the original parser. The supplementary retry is reported separately.

## Preflight and Qwen3-VL replay

From the repository root, run `python tools/preflight.py`. This exports the public files and tests a new, isolated checkout in `runs/check-*/`. It runs the CPU control, frame decoding and restoration, scoring and journal-resume tests. Five additional probe tests need the lab fixtures. The public run marks these tests as skipped. FFmpeg is required for the two real decoding tests.

With an existing lab installation, set `LAB` to its absolute path and choose one command below. Only the first command works without media. Each invocation creates a separate output directory. The working copy links to the original input directories for reading. Fresh model outputs and lab logs stay under the ignored `runs/` tree.

| Command | Additional work |
|---|---|
| `python tools/preflight.py --lab "$LAB" --archive-only` | Verify lab-only tests, public index matches, the archived generations and calibration tables |
| `python tools/preflight.py --lab "$LAB"` | Also validate all 427 media inputs, repeat WP1 and check WP2 prompt construction |
| `python tools/preflight.py --lab "$LAB" --gpu` | Also check a GPU forward and adapter gradients, then generate one answer on a real clip |
| `python tools/preflight.py --lab "$LAB" --full` | Also generate fresh Q/S and title responses, retry newly capped outputs, finish all 64 video conditions and run WP3–WP5 including new LoRA training |

The full preflight reruns the Qwen3-VL protocols only. Optional historical pilots, ASR and manual rubric grading are separate. A passed run means the code and integrity checks succeeded. It does not imply identical fresh answers. Inspect the printed directory and its `preflight.log`. To observe a long GPU run, use `tail -f` on that log. The fresh metrics are in `runs/fresh-verification/` inside the isolated working directory. Keep the public ZIP separate from all lab outputs.

## Repository layout

| Path | Purpose |
|---|---|
| `code/WP1/` | Source inventory, exact ID matching and cohort checks |
| `code/WP2/` | Question, title and transcript controls, long-video pilots and scoring |
| `code/WP3/` | Frame sampling, temporal ranking, pixel baselines and paired edits |
| `code/WP4/` | First-frame logits and context-reversal contrasts |
| `code/WP5/` | Synthetic graph generation, LoRA training and evaluation |
| `code/driver.py`, `run.py` | Shared model runtime and stage launcher |
| `code/verify_results.py` | Recompute metrics and intervals from the archived run |
| `manifests/` | IDs, file sizes, checksums, task-level binary scores, window selection and synthetic split |
| `reference/` | Saved aggregate results for comparison |
| [media/](media/README.md) | Local videos, frame packs, annotations and transcripts |
| `private/` | Original scripts, archived results, prompts, rubric grades, index snapshots and a pinned SPECTRA subset |
| `runs/` | Fresh outputs, temporary builds, checks and exports |

The source distribution contains the code, manifests and aggregate results. The lab distribution also includes the private inputs and archived runs. The videos and original frame packs are collected from the existing ML Space mounts. Model weights stay in the local model cache.

## Qwen3-VL setup

Use Python 3.12 on Linux. For CPU replay install `requirements.txt`. For fresh inference use the existing lab environment or `requirements-gpu.txt` with compatible CUDA builds of PyTorch and torchvision. The recorded GPU was an A100 80 GB with BF16 support. FFmpeg and ffprobe are required for video decoding. The recorded FFmpeg version was 4.4.2. Run without Python optimization so that integrity assertions remain enabled.

```bash
python run.py summary
python -m unittest discover -s tests -v
python run.py toy
```

These three commands work with the source distribution. The toy run checks a CPU pixel classifier and the synthetic labels. It does not fine-tune Qwen. The following commands use private inputs.

```bash
python run.py replay
python run.py title --check
python run.py retry --check
python run.py probe64 --stage plan
python code/WP3/probe64/test_probe.py
```

Replay checks the archived labels, 64 paired responses, 711 temporal outputs and 1,600 synthetic scores. It writes tables to `runs/replay/`. It requires neither the source videos nor a GPU. The archived results retain their original file names, including `wp36_results.zip`. Only WP1–WP5 are run here.

## Collect and validate media

The private installer writes the paths in `private/local.json`. You may override the three source directories with `--manim` (parent of data), `--long` (parent of videos), and `--cache` (parent of frames) on the collection command. The source mounts remain read-only to this workflow. The collector copies regular files, checks available space, validates SHA-256 for all 48 MP4 files and checks every frame pack against its archived RGB digest. A pre-existing mismatch stops that item and is reported in `private/issues.json`.

```bash
python tools/collect.py --plan
python tools/collect.py --restore
python tools/collect.py --verify
python run.py text --check
```

The optional restore flag uses FFmpeg only when a selected WP3 cache file is absent. It keeps reconstructed frames only if the decoded pixels match the archived digest. A changed video, caption file or annotation must be checked against the study version. The collector will leave a conflicting destination untouched. The full inventory has 427 files, including 72 sidecars, two archived long-benchmark metadata files and 68 annotation or transcript files. Original lecture MP4s alone occupy about 2.09 GB. The collector estimates the remaining storage using the mounted files.

To inspect frames visually, run `python tools/export_frames.py wp3` or `python tools/export_frames.py wp5`. This creates optional PNG copies under `media/frames/png/`. WP5 uses the saved split and regenerates the visual candidates. Run `python tools/export_frames.py both` to export both sets.

## Fresh experiments

The private installer points to the existing model snapshot. On another host set `QWEN_MODEL` to the local directory for revision `0c351dd01ed87e9c1b53cbc748cba10e6187ff3b`. This must include tokenizer, processor, configuration and weights. Set `ASR_MODEL` only for the optional long-video speech pilot. No stage downloads model weights.

| Command | Behavior |
|---|---|
| `python run.py wp1` | Rerun the local inventory and frozen source-index audit with the archived selection rule |
| `python run.py text --check --verify-weights` | Validate transcript prefixes, annotation hashes and the historical weight reference |
| `python run.py text` | Generate Q and S responses for 598 unique prompts |
| `python run.py title --mode prolecture` | Generate T responses for 289 unique questions |
| `python run.py retry` | Repeat only capped prompts from the original authenticated Q/S archive |
| `python run.py paired` | Recompute the paired text comparison from the saved rubric grades |
| `python run.py question` | Run the separate 25-prompt long-video pilot |
| `python run.py probe64 --stage run` | Run the 64 video-only conditions for 32 clean/edited pairs |
| `python run.py check` | GPU, tokenizer, synthetic forward and adapter gradient checks |
| `python run.py wp3 --prepare` | Decode a fresh frame cache in runs/WP3 without GPU inference |
| `python run.py wp3` | Extract or resume fresh windows and run the three temporal prompts |
| `python run.py wp4` | Use the completed local WP3 run to score both context orders |
| `python run.py wp5` | Evaluate the frozen model and three synthetic adapters |
| `python run.py video-all` | Execute WP3, WP4 and WP5 in sequence |

Use `python run.py text --score PATH_TO_GRADED_CSV` after reviewing new answers. The title runner includes a scoring utility for its review format. The archived grades are tied to the archived outputs. A fresh run does not automatically produce new rubric judgments. By default the retry command verifies the SHA-256 of the historical input ZIP. For a fresh first pass use `python run.py retry --fresh`. This checks the original prompt set, selects the newly capped generations and saves a separate archive in `runs/WP2/fresh_retry/`.

The separate long-video speech pilot uses a local MiniCPM environment with its own dependencies and trusted model code. Run `python run.py asr check-asr` and `python run.py asr asr` in that environment, then `python run.py asr check-qwen` and `python run.py asr answer` in the Qwen environment. The main WP2 transcript analysis uses the existing transcript bundles and has no ASR dependency.

The launcher builds deterministic Python zip applications in `runs/build/` to preserve the original protocol checks. The WP4 and WP5 function files share the driver’s model and processor and are assembled at build time. The executable sources remain readable under `code/`. Fresh outputs are isolated from the frozen media and results. A fresh WP3 run decodes its own frames because its protocol fingerprint differs from the original runner. A changed protocol or model needs a new output directory. WP5 trains temporary adapters and stores losses and scores. The training code leaves base checkpoint files untouched.

## Export

`python tools/export_code.py` creates `runs/prolecture-source.zip` from an explicit list of reviewed paths. Update the list when adding a new public file. Leave research inputs, local configuration and generated runs outside version control.
