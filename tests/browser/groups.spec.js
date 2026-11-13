import { test, expect } from '@playwright/test';

async function login(page,email='groups@example.invalid') {
  await page.goto('/#/login');
  await page.getByRole('textbox',{name:'Email',exact:true}).fill(email);
  await page.getByLabel(/^Password/).fill(process.env.VD_E2E_PASSWORD);
  await page.getByRole('button',{name:'Sign in',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Your organizations'})).toBeVisible();
}
async function volunteer(page,name) {
  await page.goto('/#/organizations/groups-org/volunteers/new');
  await page.getByRole('textbox',{name:'Name',exact:true}).fill(name);
  await page.getByRole('button',{name:'Save volunteer',exact:true}).click();
  await expect(page.getByRole('heading',{name,exact:true})).toBeVisible();
  return page.url().split('/').at(-1);
}
const member=(page,name)=>page.getByRole('checkbox',{name:`${name} · active`,exact:true});

test('persistent required-together groups, membership edits, profile links, and confirmed removal',async({page})=>{
  test.setTimeout(60000);await login(page);
  const alice=await volunteer(page,'Group Alice');
  await volunteer(page,'Group Beatrice');await volunteer(page,'Group Chloe');
  await page.getByRole('link',{name:'Groups',exact:true}).click();
  await page.getByRole('link',{name:'Create group',exact:true}).click();
  await page.getByLabel(/^Group name/).fill('Community Transport');
  await page.getByLabel('Group description',{exact:true}).fill('Travelling together');
  await member(page,'Group Alice').check();
  await page.getByRole('button',{name:'Save group',exact:true}).click();
  await expect(page.getByText('Select 2–100 distinct volunteer profiles.',{exact:true})).toBeVisible();
  await member(page,'Group Beatrice').check();
  await page.getByRole('button',{name:'Save group',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Community Transport',exact:true})).toBeVisible();
  const groupId=page.url().split('/').at(-1);
  await page.reload();await expect(page.getByRole('link',{name:'Group Alice',exact:true})).toBeVisible();
  await page.getByRole('link',{name:'Edit group',exact:true}).click();
  await member(page,'Group Chloe').check();
  await page.getByRole('button',{name:'Remove member Group Beatrice',exact:true}).click();
  await page.getByLabel(/^Group name/).fill('Updated Transport');
  await page.getByRole('button',{name:'Save group',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Updated Transport',exact:true})).toBeVisible();
  await expect(page.getByRole('link',{name:'Group Beatrice',exact:true})).toHaveCount(0);
  await page.getByRole('link',{name:'Group Alice',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Scheduling group',exact:true})).toBeVisible();
  await page.getByRole('link',{name:'Updated Transport',exact:true}).click();
  await page.getByRole('link',{name:'Scheduling',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Scheduling readiness',exact:true})).toBeVisible();
  await expect(page.getByText('No published assignments.',{exact:true})).toBeVisible();
  await expect(page.getByText(/Schedule generation, manual adjustments/)).toBeVisible();
  await expect(page.getByRole('button',{name:'Generate schedule',exact:true})).toHaveCount(0);
  await page.goto(`/#/organizations/groups-org/groups/${groupId}`);
  await page.getByRole('button',{name:'Remove group',exact:true}).click();
  await page.getByRole('button',{name:'Keep group',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Updated Transport',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Remove group',exact:true}).click();
  await page.getByRole('button',{name:'Confirm removal',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Scheduling groups',exact:true})).toBeVisible();
  await expect(page.getByRole('link',{name:'Updated Transport',exact:true})).toHaveCount(0);
  await page.goto(`/#/organizations/groups-org/volunteers/${alice}`);
  await expect(page.getByText('No required-together group.',{exact:true})).toBeVisible();
  expect(await page.evaluate(()=>Object.keys(localStorage))).toEqual([]);
});

test('group conflicts preserve drafts, reject occupied members, and enforce organization access',async({browser,baseURL})=>{
  test.setTimeout(60000);
  const a=await browser.newContext({baseURL}),b=await browser.newContext({baseURL});
  try {
    const first=await a.newPage(),second=await b.newPage();
    await login(first);await login(second,'groups-peer@example.invalid');
    await volunteer(first,'Concurrent Group One');await volunteer(first,'Concurrent Group Two');
    await first.goto('/#/organizations/groups-org/groups/new');
    await first.getByLabel(/^Group name/).fill('Concurrent Transport');
    await member(first,'Concurrent Group One').check();await member(first,'Concurrent Group Two').check();
    await first.getByRole('button',{name:'Save group',exact:true}).click();
    await expect(first.getByRole('heading',{name:'Concurrent Transport',exact:true})).toBeVisible();
    const groupId=first.url().split('/').at(-1),path=`/#/organizations/groups-org/groups/${groupId}/edit`;
    await first.goto(path);await second.goto(path);
    await first.getByLabel('Group description',{exact:true}).fill('First coordinator');
    await second.getByLabel('Group description',{exact:true}).fill('Preserved second draft');
    await first.getByRole('button',{name:'Save group',exact:true}).click();
    await expect(first.getByRole('heading',{name:'Concurrent Transport',exact:true})).toBeVisible();
    await second.getByRole('button',{name:'Save group',exact:true}).click();
    await expect(second.getByText(/This group changed. Reload the latest group/)).toBeVisible();
    await expect(second.getByLabel('Group description',{exact:true})).toHaveValue('Preserved second draft');
    await second.getByRole('button',{name:'Reload latest group',exact:true}).click();
    await expect(second.getByLabel('Group description',{exact:true})).toHaveValue('First coordinator');
    await second.getByText('View previous unsaved draft',{exact:true}).click();
    await second.getByRole('button',{name:'Restore previous draft for review',exact:true}).click();
    await second.getByRole('button',{name:'Save group',exact:true}).click();
    await expect(second.getByText('Preserved second draft',{exact:true})).toBeVisible();
    await first.goto('/#/organizations/groups-org/groups/new');
    await first.getByLabel(/^Group name/).fill('Duplicate Membership');
    await member(first,'Concurrent Group One').check();await member(first,'Concurrent Group Two').check();
    await first.getByRole('button',{name:'Save group',exact:true}).click();
    await expect(first.getByText('A volunteer can belong to only one required-together group.',{exact:true})).toBeVisible();
    expect(await first.evaluate(async(id)=>(await fetch(`/api/organizations/race-org/groups/${id}`)).status,groupId)).toBe(404);
    await first.goto('/#/organizations/race-org/groups');
    await expect(first.getByRole('alert')).toContainText('You do not have access');
  } finally {await a.close();await b.close();}
});
