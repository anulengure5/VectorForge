"""Package large Pages downloads as independently cacheable, retryable parts."""
import json
from pathlib import Path

dist = Path(__file__).resolve().parent / 'dist'
chunk = 1024 * 1024
files = {}
for path in sorted(dist.rglob('*')):
    if path.suffix not in {'.gz', '.wasm', '.onnx'} or not path.is_file():
        continue
    size = path.stat().st_size
    if size <= chunk or path.parent == dist:
        continue
    key = path.relative_to(dist).as_posix()
    directory = dist / 'parts' / str(len(files))
    directory.mkdir(parents=True, exist_ok=True)
    with path.open('rb') as source:
        for i in range((size+chunk-1)//chunk):
            (directory/f'{i}.bin').write_bytes(source.read(chunk))
    files[key] = dict(path=directory.relative_to(dist).as_posix(),size=size,chunk=chunk)
    path.unlink()
(dist/'parts.json').write_text(json.dumps(files))
