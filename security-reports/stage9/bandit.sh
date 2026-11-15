pip install -q bandit==1.8.6 2>/dev/null
bandit --version | head -1
bandit -q -r /src/backend/app /src/ml/healthmax_ml -x /src/backend/app/tests,/src/ml/healthmax_ml/tests -f json -o /r/bandit.json
bandit -q -r /src/backend/app /src/ml/healthmax_ml -x /src/backend/app/tests,/src/ml/healthmax_ml/tests -f txt 2>/dev/null | grep -E "^>> Issue|Severity:|Location:" | paste - - - | sed -E 's/\s+/ /g' | sort | uniq -c | sort -rn | head -60
echo; bandit -q -r /src/backend/app /src/ml/healthmax_ml -x /src/backend/app/tests,/src/ml/healthmax_ml/tests 2>/dev/null | sed -n '/Run metrics/,$p' | head -20