import assert from 'node:assert/strict'
import { chromium } from 'playwright'

const baseURL = process.env.GRIEVANCE_WEB_URL || 'http://localhost:5173'
const password = process.env.DEMO_PASSWORD || 'Testing-demo-2026!'
const args = process.env.CHROMIUM_SINGLE_PROCESS === 'true'
  ? ['--single-process', '--no-zygote', '--disable-gpu'] : []
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH, args, timeout: 30000 })
const context = await browser.newContext({ baseURL })
const page = await context.newPage()
page.setDefaultTimeout(15000)

async function signIn(email, width = 1200) {
  const signOut = page.getByRole('button', { name: 'Sign out' })
  if (await signOut.isVisible()) {
    await signOut.click()
    await signOut.waitFor({ state: 'hidden' })
  }
  await page.setViewportSize({ width, height: 900 })
  await page.goto('/login')
  await page.getByLabel('Email').fill(email + '@example.com')
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.getByRole('link', { name: 'Overview' }).waitFor()
  return page
}

async function openTicket(page, subject) {
  await page.getByRole('link', { name: 'Complaints', exact: true }).click()
  await page.getByLabel('Search complaints').fill(subject)
  await page.getByRole('link', { name: new RegExp(subject) }).click()
}

try {
  const subject = 'Browser delivery ' + Date.now()
  let citizen = await signIn('citizen', 390)
  await citizen.getByRole('main').getByRole('link', { name: 'New complaint' }).click()
  await citizen.getByLabel('Subject').fill(subject)
  await citizen.getByLabel('What happened?').fill('My ShopKart package arrived damaged. The reference is ORD-981.')
  await citizen.getByRole('button', { name: 'Submit complaint' }).click()
  await citizen.getByRole('heading', { name: subject }).waitFor()
  assert.ok(await citizen.evaluate(() => document.documentElement.scrollWidth) <= 390)
  console.log('Citizen submitted on a 390px viewport.')
  const central = await signIn('central')
  await openTicket(central, subject)
  await central.getByLabel('Destination organization').selectOption({ label: 'ShopKart' })
  await central.getByLabel('Category').first().selectOption('DAMAGED_PRODUCT')
  await central.getByLabel('Routing reason').fill('Browser integration verification')
  await central.getByRole('button', { name: 'Route complaint' }).click()
  await central.getByText('Open', { exact: true }).first().waitFor()
  console.log('Central reviewer routed to ShopKart.')
  const outside = await signIn('connecttel.admin')
  await outside.getByRole('link', { name: 'Complaints', exact: true }).click()
  await outside.getByLabel('Search complaints').fill(subject)
  await outside.getByText('No complaints match this view.').waitFor()
  assert.equal(await outside.getByRole('link', {name: new RegExp(subject)}).count(), 0)
  console.log('ConnectTel administrator sees no ShopKart case.')
  const agent = await signIn('shopkart.agent')
  await openTicket(agent, subject)
  await agent.getByRole('button', { name: 'Claim complaint' }).click()
  await agent.getByLabel('Internal note').fill('Browser private note')
  await agent.getByRole('button', { name: 'Add private note' }).click()
  await agent.getByText('Browser private note', { exact: true }).waitFor()
  await agent.getByLabel('Public reply', { exact: true }).fill('We reviewed the photos described in your complaint.')
  await agent.getByRole('button', { name: 'Send public reply' }).click()
  await agent.getByText('We reviewed the photos described in your complaint.', { exact: true }).waitFor()
  await agent.getByRole('button', { name: 'Resolve complaint' }).click()
  await agent.getByText('Resolved', { exact: true }).first().waitFor()
  citizen = await signIn('citizen', 390)
  await openTicket(citizen, subject)
  await citizen.getByRole('button', { name: 'Confirm resolution' }).waitFor()
  assert.equal(await citizen.getByText('Browser private note', { exact: true }).count(), 0)
  await citizen.getByRole('button', { name: 'Confirm resolution' }).click()
  await citizen.getByText('Closed', { exact: true }).first().waitFor()
  console.log('Agent claimed, added a private note, replied, and resolved. Citizen confirmed.')
  console.log('Playwright end-to-end workflow passed.')
} finally {
  if (browser) await browser.close()
}
