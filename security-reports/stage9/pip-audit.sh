set -u
pip install -q pip-audit==2.9.0 2>/dev/null
pip-audit --version
for f in backend-runtime backend-dev ml; do
  grep "==" /r/$f-freeze.txt | grep -v "^healthmax" | tr -d '\r' > /tmp/$f.txt
  echo "== $f $(wc -l < /tmp/$f.txt) pinned packages"
  pip-audit -r /tmp/$f.txt --no-deps --disable-pip --progress-spinner off -f json -o /r/pip-audit-$f.json
  echo "exit $?"
  pip-audit -r /tmp/$f.txt --no-deps --disable-pip --progress-spinner off 2>/dev/null | head -n 60
done