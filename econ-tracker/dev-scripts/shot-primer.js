const puppeteer = require('puppeteer');
(async () => {
  const b = await puppeteer.launch({ headless: 'new', args: ['--no-sandbox'] });
  const p = await b.newPage();
  await p.setViewport({ width: 1400, height: 1000, deviceScaleFactor: 1 });
  const click = async (t) => p.evaluate((t) => { const x=[...document.querySelectorAll('button')].find(b=>b.textContent.includes(t)); if(x){x.click();return true;} return false; }, t);
  await p.goto('http://127.0.0.1:5183/', { waitUntil: 'networkidle0' });
  await new Promise(r => setTimeout(r, 1200));
  await click('PMI · Regional Fed');
  await new Promise(r => setTimeout(r, 3500));
  // just the top of the page (primer)
  await p.screenshot({ path: 'preview-primer.png', clip: { x: 230, y: 0, width: 1170, height: 340 } });
  await b.close(); console.log('done');
})();
