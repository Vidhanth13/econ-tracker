const puppeteer = require('puppeteer');
(async () => {
  const b = await puppeteer.launch({ headless: 'new', args: ['--no-sandbox'] });
  const p = await b.newPage();
  await p.setViewport({ width: 1400, height: 900, deviceScaleFactor: 1 });
  p.on('pageerror', e => console.log('PAGEERROR:', e.message));
  for (const v of ['jolts', 'calendar', 'ppi']) {
    await p.goto(`http://127.0.0.1:5183/?view=${v}`, { waitUntil: 'networkidle0' });
    await new Promise(r => setTimeout(r, 2000));
    const hasBtn = await p.evaluate(() =>
      [...document.querySelectorAll('button')].some(b => b.textContent.includes('Run ETL')));
    console.log(v, 'Run ETL present:', hasBtn);
    await p.screenshot({ path: `C:/Users/sbhee/.openclaw/workspace/services/econ-tracker/preview-etl-${v}.png` });
  }
  await b.close();
})();
