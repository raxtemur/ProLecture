"""Build a source-only archive in runs/ without reading raw media, prompts or local settings."""
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def public_files():
    # Allow only reviewed paths, including when a lab tree has additional CSV files.
    for name in (
        '.gitattributes',
        '.gitignore',
        'METHODS.md',
        'README.md',
        'RESULTS.md',
        'code/WP1/audit.py',
        'code/WP1/summary.py',
        'code/WP2/followup/__main__.py',
        'code/WP2/followup/score.py',
        'code/WP2/paired.py',
        'code/WP2/question_only.py',
        'code/WP2/recompute.py',
        'code/WP2/retry.py',
        'code/WP2/score.py',
        'code/WP2/subtitles.py',
        'code/WP2/text.py',
        'code/WP2/title/__main__.py',
        'code/WP2/title/score.py',
        'code/WP3/extra.py',
        'code/WP3/local.py',
        'code/WP3/pairs.py',
        'code/WP3/probe64/SPECTRA_SOURCE.json',
        'code/WP3/probe64/adapter.py',
        'code/WP3/probe64/common.py',
        'code/WP3/probe64/numeric_review.py',
        'code/WP3/probe64/report.py',
        'code/WP3/probe64/run.py',
        'code/WP3/probe64/test_probe.py',
        'code/WP3/retry_rank.py',
        'code/WP3/score_wp3_retry.py',
        'code/WP3/temporal.py',
        'code/WP4/confidence.py',
        'code/WP5/control.py',
        'code/WP5/lora.py',
        'code/WP5/qwen35_control.py',
        'code/WP5/verify_prolecture_wp5.py',
        'code/driver.py',
        'code/verify_results.py',
        'manifests/archived.json',
        'manifests/files.csv',
        'manifests/lectures.csv',
        'manifests/media_sha256.json',
        'manifests/qwen_revision.json',
        'manifests/selection.json',
        'manifests/synthetic_split.json',
        'manifests/text_scores.csv',
        'manifests/videos.csv',
        'media/README.md',
        'qwen35_probe.py',
        'reference/ProLecture_paired_metrics.csv',
        'reference/WP3_retry_metrics.csv',
        'reference/WP5_Qwen35_verified.csv',
        'reference/calibration.csv',
        'reference/wp3.json',
        'reference/wp4.json',
        'reference/wp5.json',
        'requirements-analysis.txt',
        'requirements-gpu.txt',
        'requirements-qwen35.txt',
        'requirements.txt',
        'run.py',
        'tests/test_collect.py',
        'tests/test_protocol.py',
        'tests/test_qwen35.py',
        'tools/collect.py',
        'tools/compare_prolecture.py',
        'tools/export_code.py',
        'tools/export_frames.py',
        'tools/preflight.py',
        'tools/test_lab.py',
    ):
        yield ROOT / name


def main():
    folder = ROOT/'runs'
    folder.mkdir(exist_ok=True)
    result = folder/'prolecture-source.zip'
    with zipfile.ZipFile(result.with_suffix('.tmp'),'w',zipfile.ZIP_DEFLATED) as archive:
        for path in public_files():
            if path.resolve()!=path or not path.is_relative_to(ROOT):
                raise ValueError(path)
            data = path.read_bytes()
            if re.search(rb'/home/jo[v]yan/|/Use[r]s/|/mnt/da[t]a/|-----BEGI[N] .*PRIVATE KEY-----|hf_[A-Za-z0-9]{28,}', data):
                raise ValueError(f'Check private content in {path}')
            info = zipfile.ZipInfo(str(path.relative_to(ROOT)), (2026, 1, 1, 0, 0, 0))
            archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    result.with_suffix('.tmp').replace(result)
    print(result)


if __name__ == '__main__':
    main()
