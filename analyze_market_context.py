"""Describe completed tester trades using only H1 bars completed before entry."""
import bisect
import collections
import datetime as dt
import json
import statistics
from pathlib import Path

bars=json.loads(Path('reports/eurusd_h1_2022_2025.json').read_text())['history']
times=[dt.datetime.fromisoformat(b['time']) for b in bars]
assert times == sorted(times) and len(set(times))==len(times)
source=json.loads(Path('reports/trade_distribution.json').read_text())
out=[]
for year in (2023,2024,2025):
    record=next(r for r in source if r['year']==year and r['variant']=='middle')
    groups=collections.defaultdict(list)
    holding=[]
    observations=[]
    for tr in record['trades']:
        opened=dt.datetime.strptime(tr['opened'],'%Y.%m.%d %H:%M:%S')
        closed=dt.datetime.strptime(tr['closed'],'%Y.%m.%d %H:%M:%S')
        assert closed>=opened
        holding.append((closed-opened).total_seconds()/3600)
        # Count a bar only after a complete hour. Do not use opening bar or future data.
        idx=bisect.bisect_right(times,opened-dt.timedelta(hours=1))-1
        assert idx>=24 and times[idx]+dt.timedelta(hours=1)<=opened
        move=bars[idx]['close']-bars[idx-24]['close']
        signed=move*(1 if tr['side']=='buy' else -1)
        group='with_prior_move' if signed>0 else 'against_prior_move' if signed<0 else 'flat'
        groups[group].append(tr['net'])
        observations.append({'opened':tr['opened'],'side':tr['side'],'net':tr['net'],'prior_24_closed_bar_move_pips':round(move/0.0001,1),'group':group,'last_closed_bar':times[idx].isoformat()})
    assert len(observations)==record['count']
    results={k:{'count':len(v),'net_usd':round(sum(v),2),'mean_usd':round(sum(v)/len(v),2),'wins':sum(x>0 for x in v)} for k,v in sorted(groups.items())}
    assert abs(sum(x['net_usd'] for x in results.values())-record['net'])<.05
    out.append({'year':year,'count':record['count'],'net_usd':record['net'],'median_holding_hours':round(statistics.median(holding),2),'mean_holding_hours':round(statistics.mean(holding),2),'held_over_24h':sum(x>24 for x in holding),'direction_groups':results,'observations':observations})
Path('reports/market_context_analysis.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
for r in out:print(json.dumps({k:v for k,v in r.items() if k!='observations'},ensure_ascii=False))
