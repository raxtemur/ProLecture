# Local assets

| Local path | Contents |
|---|---|
| `videos/<YouTube ID>/` | 38 original MP4 files, the available VTT captions and the video metadata |
| `annotations/` and `bundles/` | 34 annotation files and 34 transcript bundles |
| `long_bench_av_v1/videos/<family>/` | Five clean and five edited MP4 files with paired questions |
| `frames/wp3/<YouTube ID>/<bin>.npz` | 237 accepted sets of 7 frames in presentation order |
| `frames/png/wp3/` | Optional PNG views of the real frames |
| `frames/png/wp5/` | Optional synthetic evaluation frames generated from the saved split |

The NPZ array named `frames` has shape (7, 288, 512, 3) and dtype uint8. Entries 0 through 2 are the context. Entries 3 through 6 are candidates A through D. In `manifests/selection.json`, timestamps are chronological. For gold order ADCB, candidate B belongs to the last timestamp. The SHA-256 digest covers the RGB array in presentation order.

The paired probe decodes frames in memory on demand. WP5 draws its own synthetic graphs. Neither requires additional MP4 files. The collection covers the study inventory only. All contents under this directory except this guide are ignored by Git.
