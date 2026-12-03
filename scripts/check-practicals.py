from pathlib import Path
import ast
import subprocess
import sys
import tempfile

files = sorted(Path("practicals").rglob("*.py"))
assert len(files) >= 12
for file in files:
    ast.parse(file.read_text(encoding="utf-8"), filename=str(file))
print(f"Syntax checked {len(files)} Python practicals")
# Only examples not requiring a server, input or external network.
for slug in ("pertemuan-04", "pertemuan-11", "pertemuan-12", "pertemuan-13", "pertemuan-14", "pertemuan-15", "pertemuan-16"):
    script = Path("practicals", slug, "main.py").resolve()
    with tempfile.TemporaryDirectory() as work:
        result = subprocess.run([sys.executable, str(script)], cwd=work, capture_output=True, text=True, timeout=10)
        assert result.returncode == 0, (slug, result.stderr)
        print(slug, "passed", result.stdout[:100].replace("\n", " "))
