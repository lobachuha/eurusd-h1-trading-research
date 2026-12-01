"""Analyze exported Strategy Tester deals; times are MetaTrader server times."""
import collections
import datetime as dt
import json
import warnings
from pathlib import Path
from openpyxl import load_workbook

warnings.filterwarnings('ignore', message='Workbook contains no default style')

def summarize(year, variant):
    stem = 'holdout_2024_middle' if year == 2024 and variant == 'middle' else f'coststudy_{year}_{variant}_100ms'
    sheet = load_workbook(f'reports/{stem}.xlsx', read_only=True, data_only=True).active
    rows = list(sheet.iter_rows(values_only=True))
    start = next(i for i, r in enumerate(rows) if r[0] == 'Deals')
    assert list(rows[start + 1][:13]) == ['Time','Deal','Symbol','Type','Direction','Volume','Price','Order','Commission','Swap','Profit','Balance','Comment']
    opened = None
    trades = []
    for r in rows[start + 2:]:
        if r[2] != 'EURUSD' or r[4] not in ('in', 'out'):
            continue
        if r[4] == 'in':
            assert opened is None, 'overlapping positions not supported'
            opened = r
        else:
            assert opened is not None and r[3] != opened[3], 'unmatched close'
            assert float(opened[5]) == float(r[5]), 'partial close not supported'
            timestamp = dt.datetime.strptime(opened[0], '%Y.%m.%d %H:%M:%S')
            net = sum(float(x or 0) for x in (opened[8], opened[9], opened[10], r[8], r[9], r[10]))
            trades.append({'opened': opened[0], 'closed': r[0], 'side': opened[3], 'lots': float(opened[5]), 'hour': timestamp.hour, 'month': timestamp.strftime('%Y-%m'), 'net': round(net, 2), 'commission': round(float(opened[8] or 0) + float(r[8] or 0), 2), 'swap': round(float(opened[9] or 0) + float(r[9] or 0), 2)})
            opened = None
    assert opened is None, 'unclosed position in report'
    expected = json.loads(Path(f'reports/{stem}.json').read_text())['report']
    assert len(trades) == expected['trades'], (len(trades), expected['trades'])
    net = round(sum(t['net'] for t in trades), 2)
    assert abs(net - expected['profit']) < .05, (net, expected['profit'])
    def aggregate(key):
        d = collections.defaultdict(lambda: {'count': 0, 'net': 0.0})
        for trade in trades:
            x=d[str(trade[key])]; x['count']+=1; x['net']+=trade['net']
        return {k:{'count':v['count'],'net':round(v['net'],2)} for k,v in sorted(d.items())}
    positive=sorted((t['net'] for t in trades if t['net']>0),reverse=True)
    lots=sum(t['lots'] for t in trades)
    return {'year':year,'variant':variant,'count':len(trades),'net':net,'commission':round(sum(t['commission'] for t in trades),2),'swap':round(sum(t['swap'] for t in trades),2),'round_turn_lots':round(lots,2),'illustrative_commission_usd_per_lot':7,'net_less_illustrative_commission':round(net-7*lots,2),'by_month':aggregate('month'),'by_side':aggregate('side'),'by_hour_server':aggregate('hour'),'top_three_profit_sum':round(sum(positive[:3]),2),'net_without_top_three_winners':round(net-sum(positive[:3]),2),'trades':trades}

results=[summarize(y,v) for y in (2023,2025) for v in ('fixed','middle')] + [summarize(2024,'middle')]
Path('reports/trade_distribution.json').write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
for r in results:
    print(json.dumps({k:v for k,v in r.items() if k!='trades'},ensure_ascii=False))
