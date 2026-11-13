import { test, expect } from '@playwright/test';

test.use({ timezoneId: 'Asia/Tokyo' });
async function login(page, email='readiness@example.invalid') {
  await page.goto('/#/login');
  await page.getByRole('textbox',{name:'Email',exact:true}).fill(email);
  await page.getByLabel(/^Password/).fill(process.env.VD_E2E_PASSWORD);
  await page.getByRole('button',{name:'Sign in',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Your organizations'})).toBeVisible();
}
async function volunteer(page,name) {
  await page.goto('/#/organizations/readiness-org/volunteers/new');
  await page.getByRole('textbox',{name:'Name',exact:true}).fill(name);
  await page.getByRole('button',{name:'Save volunteer',exact:true}).click();
  await expect(page.getByRole('heading',{name,exact:true})).toBeVisible();
  return page.url().split('/').at(-1);
}
async function preview(page,volunteerId,eventId) {
  await page.goto(`/#/organizations/readiness-org/volunteers/${volunteerId}/eligibility`);
  await page.getByLabel('Event',{exact:true}).selectOption(eventId);
  await page.getByLabel('Event role',{exact:true}).selectOption({label:'Serving'});
  await page.getByRole('button',{name:'Preview eligibility',exact:true}).click();
}

test('qualification catalog, volunteer attestation, role requirements, availability, exceptions and authoritative preview',async({page,browser,baseURL})=>{
  test.setTimeout(60000);
  await login(page);
  await page.getByRole('link',{name:'Open workspace',exact:true}).click();
  await page.getByRole('link',{name:'Qualifications',exact:true}).click();
  await page.getByRole('link',{name:'Create qualification',exact:true}).click();
  await page.getByLabel(/^Qualification name/).fill('Food Safety');
  await page.getByLabel('Qualification description',{exact:true}).fill('Coordinator attested');
  await page.getByRole('button',{name:'Save qualification',exact:true}).click();
  await page.getByRole('link',{name:'Edit Food Safety',exact:true}).click();
  await page.getByLabel(/^Qualification name/).fill('Food Safety Certified');
  await page.getByRole('button',{name:'Save qualification',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Food Safety Certified',exact:true})).toBeVisible();
  const volunteerId=await volunteer(page,'Readiness Volunteer');
  await page.getByRole('link',{name:'Manage volunteer qualifications',exact:true}).click();
  await page.getByLabel('Food Safety Certified',{exact:true}).check();
  await page.getByRole('button',{name:'Save changes',exact:true}).click();
  await expect(page.getByText('Changes saved.',{exact:true})).toBeVisible();
  await page.goto('/#/organizations/readiness-org/events/new');
  await page.getByLabel(/^Event name/).fill('Eligibility Dinner');
  await page.getByLabel(/^Event date/).fill('2027-07-15');
  await page.getByLabel(/^Location/).fill('Community Hall');
  await page.getByLabel(/^Role 1 name/).fill('Serving');
  await page.getByLabel('Food Safety Certified',{exact:true}).check();
  await page.getByLabel('Role 1 eligibility notes',{exact:true}).fill('Food safety certification required');
  await page.getByRole('button',{name:'Save event',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Eligibility Dinner',exact:true})).toBeVisible();
  const eventId=page.url().split('/').at(-1);
  await page.goto(`/#/organizations/readiness-org/volunteers/${volunteerId}/availability`);
  await expect(page.getByText(/Organization timezone: America\/New_York/)).toBeVisible();
  await page.getByLabel('Define Thursday',{exact:true}).check();
  await page.getByRole('button',{name:'Add Thursday interval',exact:true}).click();
  await page.getByRole('button',{name:'Save changes',exact:true}).click();
  await expect(page.getByText('Changes saved.',{exact:true})).toBeVisible();
  await preview(page,volunteerId,eventId);
  await expect(page.getByText(/Eligibility requirement needs coordinator review/)).toBeVisible();
  await page.goto(`/#/organizations/readiness-org/events/${eventId}/edit`);
  await page.getByLabel('Role 1: all eligibility notes are covered by selected qualifications',{exact:true}).check();
  await page.getByRole('button',{name:'Save event',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Eligibility Dinner',exact:true})).toBeVisible();
  await page.goto(`/#/organizations/readiness-org/volunteers/${volunteerId}/availability`);
  await page.getByLabel('New exception date',{exact:true}).fill('2027-07-15');
  await page.getByRole('button',{name:'Add date exception',exact:true}).click();
  await page.getByRole('button',{name:'Save changes',exact:true}).click();
  await expect(page.getByText('Changes saved.',{exact:true})).toBeVisible();
  await preview(page,volunteerId,eventId);
  await expect(page.getByText(/Not available during the full event/)).toBeVisible();
  await page.goto(`/#/organizations/readiness-org/volunteers/${volunteerId}/availability`);
  await page.getByRole('button',{name:'Add 2027-07-15 interval',exact:true}).click();
  await page.getByLabel('2027-07-15 interval 1 start',{exact:true}).fill('10:00');
  await page.getByLabel('2027-07-15 interval 1 end',{exact:true}).fill('11:00');
  await page.getByRole('button',{name:'Save changes',exact:true}).click();
  await expect(page.getByText('Changes saved.',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Remove exception 2027-07-15',exact:true}).click();
  await page.getByRole('button',{name:'Save changes',exact:true}).click();
  await expect(page.getByText('Changes saved.',{exact:true})).toBeVisible();
  await page.reload();
  await expect(page.getByLabel('Thursday interval 1 start',{exact:true})).toHaveValue('09:00:00');
  await expect(page.getByRole('button',{name:'Remove exception 2027-07-15',exact:true})).toHaveCount(0);
  await preview(page,volunteerId,eventId);
  await expect(page.getByRole('heading',{name:'Available and qualified',exact:true})).toBeVisible();
  await page.reload();
  await page.getByLabel('Event',{exact:true}).selectOption(eventId);
  await page.getByLabel('Event role',{exact:true}).selectOption({label:'Serving'});
  await page.getByRole('button',{name:'Preview eligibility',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Available and qualified',exact:true})).toBeVisible();
  expect(await page.evaluate(()=>Object.keys(localStorage))).toEqual([]);
  const context=await browser.newContext({baseURL});
  try {
    const outsider=await context.newPage();await login(outsider,'race-a@example.invalid');
    expect(await outsider.evaluate(async(id)=>(await fetch(`/api/organizations/readiness-org/volunteers/${id}/availability`)).status,volunteerId)).toBe(404);
  } finally {await context.close();}
});

test('availability validation, stale shared revision, and safe draft recovery',async({browser,baseURL})=>{
  const a=await browser.newContext({baseURL}),b=await browser.newContext({baseURL});
  try {
    const first=await a.newPage(),second=await b.newPage();
    await login(first);await login(second,'readiness-peer@example.invalid');
    const id=await volunteer(first,'Concurrent Availability');
    const path=`/#/organizations/readiness-org/volunteers/${id}/availability`;
    await first.goto(path);await second.goto(path);
    for(const page of [first,second]) {await page.getByLabel('Define Monday',{exact:true}).check();await page.getByRole('button',{name:'Add Monday interval',exact:true}).click();}
    await second.getByLabel('Monday interval 1 end',{exact:true}).fill('18:00');
    await first.getByLabel('Monday interval 1 end',{exact:true}).fill('08:00');
    await first.getByRole('button',{name:'Save changes',exact:true}).click();
    await expect(first.getByRole('alert')).toContainText('End must follow start');
    await first.getByLabel('Monday interval 1 end',{exact:true}).fill('17:00');
    await first.getByRole('button',{name:'Save changes',exact:true}).click();
    await expect(first.getByText('Changes saved.',{exact:true})).toBeVisible();
    await second.getByRole('button',{name:'Save changes',exact:true}).click();
    await expect(second.getByRole('alert')).toContainText('Another coordinator');
    await expect(second.getByLabel('Monday interval 1 end',{exact:true})).toHaveValue('18:00');
    await second.getByRole('button',{name:'Reload latest volunteer data',exact:true}).click();
    await expect(second.getByLabel('Monday interval 1 end',{exact:true})).toHaveValue('17:00:00');
    await second.getByText('Previous unsaved draft',{exact:true}).click();
    await expect(second.getByText(/Monday: 09:00–18:00/)).toBeVisible();
  } finally {await a.close();await b.close();}
});

test('volunteer grants cannot authorize readiness management',async({page})=>{
  await login(page,'browser-volunteer@example.invalid');
  await page.goto('/#/organizations/browser-org/qualifications');
  await expect(page.getByRole('alert')).toContainText('Only active coordinators');
  expect(await page.evaluate(async()=>(await fetch('/api/organizations/browser-org/qualifications')).status)).toBe(403);
});
