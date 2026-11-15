pip install -q pip-audit==2.9.0 2>/dev/null
for f in backend-runtime backend-dev ml; do
  grep "==" /r/after-$f-freeze.txt | grep -v -E "^(healthmax-ml|torch)==" | tr -d '\r' > /tmp/$f.txt
  echo "== $f (after): $(wc -l < /tmp/$f.txt) packages"
  pip-audit -r /tmp/$f.txt --no-deps --disable-pip --progress-spinner off -f json -o /r/after-pip-audit-$f.json 2>/dev/null
  pip-audit -r /tmp/$f.txt --no-deps --disable-pip --progress-spinner off 2>/dev/null | tail -n 12
done