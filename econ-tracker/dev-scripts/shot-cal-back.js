const puppeteer = require('puppeteer');
(async () => {
  const b = await puppeteer.launch({ headless: 'new', args: ['--no-sandbox'] });
  const p = await b.newPage();
  await p.setViewport({ width: 1400, height: 1000, deviceScaleFactor: 1 });
  await p.goto('http://127.0.0.1:5183/?view=calendar', { waitUntil: 'networkidle0' });
  await new Promise(r => setTimeout(r, 1500));
  // click the "3M" lookback button
  const clicked = await p.evaluate(() => {
    const btn = [...document.querySelectorAll('button')].find(b => b.textContent.trim() === '3M');
    if (btn) { btn.click(); return true; } return false;
  });
  console.log('3M clicked:', clicked);
  await new Promise(r => setTimeout(r, 2500));
  const pastCount = await p.evaluate(() => (document.body.innerText.match(/USD/g) || []).length);
  console.log('USD rows visible (approx):', pastCount);
  await p.screenshot({ path: 'C:/Users/sbhee/.openclaw/workspace/services/econ-tracker/preview-cal-3m.png' });
  await b.close();
})();
