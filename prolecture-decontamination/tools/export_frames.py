"""Export human-readable versioned PNGs of the WP3 and WP5 model inputs."""
import argparse
import io
import sys
from PIL import Image
from collect import MAN, MEDIA, ROOT, load, safe_path, save_bytes, validate_frame

sys.path.insert(0, str(ROOT/'code/WP5'))
import control


def export(subset, key, frames):
    for label, frame in zip(('context1','context2','context3','A','B','C','D'), frames, strict=True):
        buf = io.BytesIO()
        Image.fromarray(frame).save(buf,format='PNG')
        save_bytes(safe_path(MEDIA, f'frames/png/{subset}/{key}/{label}.png'),buf.getvalue())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=['wp3','wp5','both'], default='both',nargs='?')
    args = parser.parse_args()
    if args.stage in ('wp3','both'):
        for vid, rows in load(MAN/'selection.json').items():
            for q in rows['accepted']:
                export('wp3', q['key'],validate_frame(safe_path(MEDIA, 'frames/wp3/'+vid+'/'+q['file']),q))
        print('WP3 exported 237 x 7 frames')
    if args.stage in ('wp5','both'):
        for row in load(MAN/'synthetic_split.json'):
            shown = control.frames(row)[[0,1,2]+[3+j for j in row['shown']]]
            export('wp5', f"{row['split']}/{row['id']:03}", shown)
        print('WP5 rendered 400 x 7 frames in test presentation order')


if __name__ == '__main__':
    main()
