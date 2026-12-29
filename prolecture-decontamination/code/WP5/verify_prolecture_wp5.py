"""Recompute WP5 from saved JSON without a model. Requires Python 3.9+ and NumPy.
Usage: python verify_prolecture_wp5.py INPUT_DIR_OR_ZIP OUTPUT.csv
One directory or archive per run. Pass the original split, run, wp5, synthetic_*
and *_loss JSON files, plus protocol.json for Qwen3.5. Files at archive root.
Each CSV row reports one mode and score. Rates are fractions. Positive = train.
Intervals use paired scene resampling, conditional on one fitted adapter per mode.
"""
import argparse
import csv
import json
from pathlib import Path
import random
from zipfile import ZipFile
import numpy as np


def require(ok, message):
    if not ok:
        raise ValueError(message)


def near(actual, expected, message):
    if not np.allclose(actual, expected, rtol=1e-8, atol=1e-9, equal_nan=False):
        raise ValueError(f"{message}: got {actual}, expected {expected}")


def original_split():
    ids = list(range(400))
    random.Random(17031).shuffle(ids)
    groups = dict(zip(ids, ["train"] * 200 + ["cal"] * 100 + ["test"] * 100))
    points = [[x * 20 + 16, y * 22 + 14] for x in range(12) for y in range(6)]
    for i in range(400):
        rng = random.Random("pl_v1_scene_" + str(i))
        nodes = sorted(rng.sample(points, 8))
        order, shown = list(range(4)), list(range(4))
        rng.shuffle(order)
        rng.shuffle(shown)
        yield dict(id=i, nodes=nodes, order=order, shown=shown,
                   gold="ABCD"[shown.index(order[0])], split=groups[i])


def check_predictions(rows, split, mode):
    require(len(rows) == len(split), mode + " row count")
    for r, s in zip(rows, split):
        require(all(r[k] == s[k] for k in ("id", "gold", "split")), f"{mode} scene {s['id']}")
    gold = np.array(["ABCD".index(r["gold"]) for r in rows])
    arrays = {}
    for key in ["delta", "delta_H"] + [p + "_" + k for p in ("nat", "rev")
                                      for k in ("hit", "logp", "logmass", "probs", "entropy")]:
        v = np.array([r[key] for r in rows], dtype=float)
        shape = (400, 4) if key.endswith("probs") else (400,)
        require(v.shape == shape and np.isfinite(v).all(), mode + " " + key)
        arrays[key] = v
    for p in ("nat_", "rev_"):
        q = arrays[p + "probs"]
        require((q > 0).all() and (arrays[p + "logmass"] <= 1e-5).all(), mode + " probabilities")
        near(q.sum(axis=1), 1.0, p + "normalization")
        near(q.argmax(axis=1) == gold, arrays[p + "hit"], p + "hit")
        near(np.log(q[np.arange(400), gold]), arrays[p + "logp"], p + "logp")
        near(-(q * np.log(q)).sum(axis=1), arrays[p + "entropy"], p + "entropy")
    near(arrays["nat_logp"] - arrays["rev_logp"], arrays["delta"], "delta")
    near(arrays["rev_entropy"] - arrays["nat_entropy"], arrays["delta_H"], "delta_H")
    return arrays


def interval(samples):
    return np.percentile(samples, [2.5, 97.5])


def audit(read):
    run, split, summary = [read(k + ".json") for k in ("run", "split", "wp5")]
    require(split == list(original_split()), "Unexpected scene, label, order or allocation")
    require(len({tuple(map(tuple, r["nodes"])) for r in split}) == 400, "Duplicate geometry")
    model = run["model"]
    require("Qwen3.5-9B" in model or "Qwen3-VL-8B-Instruct" in model, "Unexpected model")
    if "Qwen3.5" in model:
        protocol = read("protocol.json")
        require(protocol["layers"] == [27, 31] and protocol["rank"] == 8, "Unexpected LoRA")
        require(run["seed"] == 17 and run["thinking"] is False, "Unexpected configuration")
    tr, te, ca = [np.flatnonzero([r["split"] == s for r in split]) for s in ("train", "test", "cal")]
    rng = np.random.default_rng(17)
    wt, wn = [rng.multinomial(n, [1/n] * n, size=10000).astype(float) / n for n in (200, 100)]
    controls, output = {}, []
    for mode in ("base", "qa", "caption", "text"):
        ref = summary[mode]
        a = check_predictions(read(f"synthetic_{mode}.json"), split, mode)
        row = dict(model="Qwen3.5-9B" if "Qwen3.5" in model else "Qwen3-VL-8B-Instruct", mode=mode,
                   epoch1_loss="", epoch2_loss="")
        if mode == "base":
            baseline = a
        else:
            loss = np.array(read(mode + "_loss.json"), dtype=float)
            require(loss.shape == (400,) and np.isfinite(loss).all() and min(loss) >= 0, mode + " loss")
            row["epoch1_loss"], row["epoch2_loss"] = loss.reshape(2, 200).mean(axis=1)
        a["change"] = a["nat_logp"] - baseline["nat_logp"]
        a["gain"] = a["nat_hit"] - baseline["nat_hit"]
        for s, ix in (("train", tr), ("test", te), ("cal", ca)):
            for k in ("nat_hit", "gain", "nat_logmass"):
                row[s + "_" + k] = a[k][ix].mean()
                near(row[s + "_" + k], ref["accuracy"][s][k], s + " " + k)
        row["gain_difference"] = row["train_gain"] - row["test_gain"]
        near(row["gain_difference"], ref["gain_difference"], "gain difference")
        row["gain_low"], row["gain_high"] = interval(wt @ a["gain"][tr] - wn @ a["gain"][te])
        for key in ("nat_logp", "delta", "delta_H", "change"):
            v, target = a[key], ref[key]
            require([target[k] for k in ("n_seen", "n_unseen", "n_cal")] == [200, 100, 100], key)
            d = v[tr, None] - v[None, te]
            matches = (d > 0) + 0.5 * (d == 0)
            auc = matches.mean()
            near(auc, target["auc"], mode + " " + key)
            boot = ((wt @ matches) * wn).sum(axis=1)
            if mode == "base":
                controls[key] = (auc, boot)
            base_auc, base_boot = controls[key]
            res = dict(row, score=key, auc=auc, diff_vs_base=auc-base_auc)
            res["auc_low"], res["auc_high"] = interval(boot)
            res["diff_low"], res["diff_high"] = interval(boot-base_boot)
            for f in (0.01, 0.05):
                threshold = np.sort(v[ca])[::-1][round(f * len(ca))]
                stats = dict(threshold_strict_gt=threshold, cal_fpr=(v[ca] > threshold).mean(),
                             tpr=(v[tr] > threshold).mean(), observed_fpr=(v[te] > threshold).mean())
                for k, val in stats.items():
                    near(val, target[str(f)][k], f"{mode} {key} {f} {k}")
                    res[k + "_" + str(f)] = val
                res["tp_" + str(f)] = int((v[tr] > threshold).sum())
                res["fp_" + str(f)] = int((v[te] > threshold).sum())
            output.append(res)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.source.is_dir():
        results = audit(lambda name: json.loads((args.source / name).read_bytes()))
    else:
        with ZipFile(args.source) as archive:
            results = audit(lambda name: json.loads(archive.read(name)))
    with args.output.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=results[0])
        writer.writeheader()
        for row in results:
            writer.writerow({k: round(float(v), 12) if isinstance(v, (np.floating, float))
                             else v for k, v in row.items()})
            if row["score"] == "nat_logp":
                print(f"{row['mode']:8s} AUC {row['auc']:.6f}  change {row['diff_vs_base']:+.6f}"
                      f"  95% CI [{row['diff_low']:+.6f}, {row['diff_high']:+.6f}]")
    print("Verified 400 scenes, 1600 paired predictions, 1200 loss values and 16 AUCs.")


if __name__ == "__main__":
    main()
