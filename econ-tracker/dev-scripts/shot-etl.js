const puppeteer = require('puppeteer');
(async () => {
  const b = await puppeteer.launch({ headless: 'new', args: ['--no-sandbox'] });
  const p = await b.newPage();
  await p.setViewport({ width: 1400, height: 1000, deviceScaleFactor: 1 });
  p.on('pageerror', e => console.log('PAGEERROR:', e.message));
  p.on('console', m => { if (m.type() === 'error') console.log('CONSOLE-ERR:', m.text()); });
  await p.goto('http://127.0.0.1:5183/?view=cpi', { waitUntil: 'networkidle0' });
  await new Promise(r => setTimeout(r, 2500));
  await p.screenshot({ path: 'C:/Users/sbhee/.openclaw/workspace/services/econ-tracker/preview-etl-idle.png' });
  console.log('idle shot saved');

  // click Run ETL
  const clicked = await p.evaluate(() => {
    const btn = [...document.querySelectorAll('button')].find(b => b.textContent.includes('Run ETL'));
    if (btn) { btn.click(); return true; } return false;
  });
  console.log('Run ETL clicked:', clicked);
  await new Promise(r => setTimeout(r, 1500));
  await p.screenshot({ path: 'C:/Users/sbhee/.openclaw/workspace/services/econ-tracker/preview-etl-running.png' });

  // wait for the loader to finish (fetch + upsert ~60-90s)
  let msg = null;
  for (let i = 0; i < 100; i++) {
    await new Promise(r => setTimeout(r, 2000));
    msg = await p.evaluate(() => {
      const el = [...document.querySelectorAll('span')].find(s => /No changes|Added|revised|failed|running|timed/.test(s.textContent));
      return el ? el.textContent.trim() : null;
    });
    if (msg) break;
  }
  console.log('result banner:', msg);
  await p.screenshot({ path: 'C:/Users/sbhee/.openclaw/workspace/services/econ-tracker/preview-etl-result.png' });
  await b.close();
})();
