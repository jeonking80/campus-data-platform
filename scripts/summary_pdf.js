// docs/summary.html을 A4 PDF로 만든다. 실행: node scripts/summary_pdf.js (준비: npm --prefix web ci, Chromium과 한글 글꼴)
const { join } = require('node:path')
const { pathToFileURL } = require('node:url')
const { chromium } = require('../web/node_modules/@playwright/test')

const DOCS = join(__dirname, '..', 'docs')
;(async () => {
  const browser = await chromium.launch()
  const page = await browser.newPage()
  await page.goto(pathToFileURL(join(DOCS, 'summary.html')).href)
  // 저장소 안의 상대 주소를 PDF에서도 열리게 바꾼다
  await page.evaluate((docs) => {
    for (const a of document.querySelectorAll('a')) a.href = new URL(a.getAttribute('href'), docs).href
    return document.fonts.ready
  }, 'https://github.com/jeonking80/campus-data-platform/blob/main/docs/')
  await page.pdf({ path: join(DOCS, 'summary.pdf'), preferCSSPageSize: true, printBackground: true, tagged: true })
  await browser.close()
})()
