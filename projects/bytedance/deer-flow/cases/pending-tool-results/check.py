import json,sys
from pathlib import Path
for path, fixed in zip(sys.argv[1:], (False, True), strict=True):
    cases = {}
    for line in Path(path).read_text().splitlines():
        if line.startswith('{'):
            rows.append(json.loads(line))
        else:
            rows = cases[line] = []
    assert set(cases) == {m+'-'+c for m in ('full','delta') for c in ('partial','complete','advance')}
    for name, rows in cases.items():
        partial = name.endswith('partial')
        kept = fixed or name.endswith('advance')
        good = sorted(k+':success' for k in ('ABD' if partial else 'ABCD'))
        assert sorted(rows[1]['tools']) == good
        assert [v['event'] for v in rows[2:5]] == ['followup1','followup2','followup3']
        for v in rows[1:5]:
            assert v['http']==200 and not v['pending']
        for v in rows[2:5]:
            assert sorted(v['tools']) == (good if kept else [])
        model = [v['tools'] for v in rows if v['event']=='model' and v['tools']]
        assert len(model)>=3
        for batch in model[-3:]:
            assert sorted((k if k!='call_hitl_1' else 'C')+':'+s for k,s,_ in batch)==[k+(':success' if kept and k+':success' in good else ':error') for k in 'ABCD']
        assert sorted(rows[-1]['starts']) == sorted(['start A','start B','start D']+([] if partial else ['enter C']))
        assert rows[-1]['file_bytes'] == (0 if partial else 2)
        print(path, name, 'OK')
