"""Export only public account metrics and already-public Bilibili receipts."""
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import sys
from urllib.request import Request, urlopen


SNAPSHOTS = {
    'baseline': ('fc4c4bd8c4e65cba66b74b690b7c6543975dc373', '2026-12-05T16:51:42+08:00'),
    'refresh': ('784dcd64975ed29c204b3049bc7cd8a96e62bc0a', '2026-12-06T11:45:13+08:00'),
}
BASE = 'https://raw.githubusercontent.com/fastisrealslow/bilingual-subtitle-burner'
CN = timezone(timedelta(hours=8))


def load(revision, filename):
    request = Request(f'{BASE}/{revision}/site/{filename}', headers={'User-Agent': 'dashboard-replay'})
    with urlopen(request, timeout=40) as response:
        raw = response.read(35_000_001)
    if len(raw) > 35_000_000:
        raise ValueError('Snapshot exceeds limit')
    return json.loads(raw)


def timestamp(row, parent):
    # Match the monitoring page: publish_time can be the source video's date.
    for value in (row.get('ts'), parent.get('ts')):
        if type(value) in (int, float) and 1_500_000_000 < value < 2_100_000_000:
            return datetime.fromtimestamp(value, CN)
    return None


def published_rows(state, reference):
    earliest = reference.date() - timedelta(days=6)
    result = {}
    for batch in state['published'].values():
        parts = batch.get('parts') or [{'bvid': bvid} for bvid in batch.get('bvids', [])] or [batch]
        for part in parts:
            bvid = part.get('bvid')
            if not isinstance(bvid, str) or not re.fullmatch(r'BV[0-9a-zA-Z]{10}', bvid):
                continue
            if part.get('status') in {'skipped', 'rejected', 'failed'}:
                continue
            at = timestamp(part, batch)
            if at is None or not earliest <= at.date() <= reference.date() or at > reference:
                continue
            result[bvid] = {'bvid': bvid, 'title': str(part.get('title') or batch.get('title') or '')[:160],
                            'at': at.isoformat(), 'day': at.date().isoformat()}
    return sorted(result.values(), key=lambda row: row['at'], reverse=True)


def number(value):
    return value if type(value) in (int, float) and 0 <= value < 1_000_000_000_000 else None


def peers(stats):
    keys = ('fans', 'recent30_count', 'recent30_median', 'play_per_fan', 'top_play')
    latest = ('sample_count', 'play_count', 'play_median', 'play_total', 'play_max', 'over_1k',
              'play_per_fan', 'likes_per_1k')
    return [{'name': str(peer['name'])[:80], **{key: number(peer.get(key)) for key in keys},
             'latest30': {key: number((peer.get('latest30') or {}).get(key)) for key in latest}}
            for peer in stats['peers']]


def main():
    name, stock_path, dest = sys.argv[1:]
    revision, as_of = SNAPSHOTS[name]
    stats = load(revision, 'stats.json')
    state = load(revision, 'fc_state.json')
    collected = datetime.fromisoformat(stats['generated_at']).astimezone(CN)
    reference = datetime.fromisoformat(as_of)
    rows = published_rows(state, reference)
    counts = Counter(row['day'] for row in rows)
    comparison = peers(stats)
    if not rows or len(comparison) < 2:
        raise ValueError('Both public sections must contain data')
    stock = json.loads(Path(stock_path).read_text())
    if stock['posted'] is not False or stock['tested_stock_count'] != 1 or stock['simulated_receipt_count'] != 1:
        raise ValueError('Private stock idempotency or simulated receipt failed')
    output = {'snapshot': name, 'stats_collected_at': collected.isoformat(),
              'published_through': max(row['at'] for row in rows), 'peer_accounts': comparison,
              'daily': [{'day': day, 'count': counts[day]} for day in sorted(counts, reverse=True)],
              'published': rows, 'test_stock': stock}
    Path(dest).write_text(json.dumps(output, ensure_ascii=False, allow_nan=False))


if __name__ == '__main__':
    main()
