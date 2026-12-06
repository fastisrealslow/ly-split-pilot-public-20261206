const byId = id => document.getElementById(id);
const format = n => Number.isFinite(n) ? n.toLocaleString('zh-CN') : '—';

function create(tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}

function table(target, headings, rows) {
  const thead = create('thead');
  const header = create('tr');
  headings.forEach(text => header.append(create('th', text)));
  thead.append(header);
  const tbody = create('tbody');
  for (const data of rows) {
    const row = create('tr');
    data.forEach(text => row.append(create('td', text)));
    tbody.append(row);
  }
  byId(target).replaceChildren(thead, tbody);
}

async function refresh() {
  try {
    const response = await fetch(`dashboard.json?t=${Date.now()}`, {cache: 'no-store'});
    if (!response.ok) throw new Error('Data unavailable');
    const data = await response.json();
    table('peers', ['账号', '粉丝', '近30天条数', '近30天播放中位', '最近30条样本', '最近30条播放中位'],
      data.peer_accounts.map(p => [p.name, format(p.fans), format(p.recent30_count),
        format(p.recent30_median), format(p.latest30.sample_count), format(p.latest30.play_median)]));
    table('daily', ['日期', '已发布条数'], data.daily.map(d => [d.day, format(d.count)]));
    byId('published').replaceChildren(...data.published.map(p => {
      const item = create('li');
      const link = create('a', p.title || p.bvid);
      link.href = `https://www.bilibili.com/video/${p.bvid}`;
      item.append(link, ` · ${p.at.slice(0, 16).replace('T', ' ')}`);
      return item;
    }));
    const stock = data.test_stock;
    byId('stock').textContent = `已核验库存 ${stock.tested_stock_count} 条 · 本轮新增 ${stock.added} 条 · 模拟回执 ${stock.simulated_receipt_count} 条 · 无实际投稿`;
    byId('status').textContent = `播放采集 ${data.stats_collected_at.replace('T', ' ')} · 发布回执截至 ${data.published_through.replace('T', ' ')}`;
  } catch {
    byId('status').textContent = '测试数据刷新失败，可重试。';
  }
}

byId('refresh').addEventListener('click', refresh);
refresh();
setInterval(refresh, 30_000);
