import { randomBytes } from 'node:crypto';
import { test, expect } from '@playwright/test';
const account=()=>({name:'Feature Coordinator',email:`features-${randomBytes(8).toString('hex')}@example.invalid`,password:randomBytes(20).toString('hex')});
async function register(page,person,route='/#/register'){
  await page.goto(route);await page.getByLabel(/^Name/).fill(person.name);await page.getByLabel(/^Email/).fill(person.email);await page.getByLabel(/^Password/).fill(person.password);await page.getByLabel(/^Confirm password/).fill(person.password);await page.getByRole('button',{name:'Create Account',exact:true}).click();
}
async function api(page,path,body,method='POST'){
  return page.evaluate(async({path,body,method})=>{const {csrf_token}=await(await fetch('/api/auth/csrf')).json();const response=await fetch(path,{method,headers:{'Content-Type':'application/json','X-CSRFToken':csrf_token,'Idempotency-Key':crypto.randomUUID()},body:JSON.stringify(body)});if(!response.ok)throw new Error(`${response.status}: ${await response.text()}`);return response.json();},{path,body,method});
}
async function organization(page){
  await expect(page.getByRole('heading',{name:'Welcome to Volunteer Desk'})).toBeVisible();
  await page.getByRole('link',{name:'Create your first organization'}).click();await page.getByLabel(/^Organization name/).fill('Final Feature Community');await page.getByLabel(/^Timezone/).fill('UTC');await page.getByRole('button',{name:'Save organization'}).click();await expect(page.getByRole('heading',{name:'Final Feature Community',exact:true})).toBeVisible();return new URL(page.url()).hash.split('/')[2];
}

test('coordinator imports, invites a household, volunteers request, optimized publication updates credits and reports',async({browser,baseURL})=>{
  test.setTimeout(120000);
  const cc=await browser.newContext({baseURL}),vc=await browser.newContext({baseURL});
  try{
    const c=await cc.newPage(),v=await vc.newPage(),person=account();await register(c,person);const org=await organization(c),base=`/#/organizations/${org}`,root=`/api/organizations/${org}`;
    await c.goto(base+'/imports');await c.getByLabel('Volunteer spreadsheet',{exact:true}).setInputFiles({name:'volunteers.csv',mimeType:'text/csv',buffer:Buffer.from('First name,Last name,Email,Phone,Notes\nAnn,Lee,ann@example.invalid,555-0100,Welcome\nBen,Doe,ben@example.invalid,555-0101,Welcome\n')});
    await expect(c.getByRole('heading',{name:'2. Map spreadsheet columns'})).toBeVisible();await c.getByRole('button',{name:'Preview and validate records'}).click();await expect(c.getByText('2 of 2 rows selected.',{exact:false})).toBeVisible();await c.getByRole('button',{name:'Confirm import of 2 volunteers'}).click();await expect(c.getByRole('heading',{name:'Import complete'})).toBeVisible();
    await c.getByRole('link',{name:'Create volunteer invitations'}).click();await c.getByRole('checkbox',{name:'Ann Lee',exact:true}).check();await c.getByRole('checkbox',{name:'Ben Doe',exact:true}).check();await c.getByRole('button',{name:'Generate invitation',exact:true}).click();const link=await c.getByLabel('Shareable invitation link').inputValue();
    await v.goto(link);await v.getByRole('link',{name:'Create account to join'}).click();const volunteer={...account(),name:'Household Contact'};await v.getByLabel(/^Name/).fill(volunteer.name);await v.getByLabel(/^Email/).fill(volunteer.email);await v.getByLabel(/^Password/).fill(volunteer.password);await v.getByLabel(/^Confirm password/).fill(volunteer.password);await v.getByRole('button',{name:'Create Account',exact:true}).click();await expect(v.getByRole('button',{name:'Accept invitation',exact:true})).toBeVisible();await v.getByRole('button',{name:'Accept invitation',exact:true}).click();
    await expect(v.getByRole('heading',{name:'Volunteer dashboard',exact:true})).toBeVisible();const profiles=await v.getByLabel('Volunteer profile',{exact:true}).locator('option').evaluateAll(options=>options.map(o=>({id:o.value,name:o.textContent})));
    expect(profiles).toHaveLength(2);
    const created=await api(c,root+'/events',{name:'Service Morning',date:'2099-01-01',start_time:'09:00',end_time:'12:00',status:'open',location:'Community Hall',roles:[{name:'Helper',required_count:1}]});
    for(const profile of profiles){
      await v.getByLabel('Volunteer profile',{exact:true}).selectOption(profile.id);await v.getByRole('link',{name:'My Availability',exact:true}).click();await v.getByLabel('New exception date',{exact:true}).fill('2099-01-01');await v.getByRole('button',{name:'Add date exception',exact:true}).click();await v.getByRole('button',{name:'Add 2099-01-01 interval',exact:true}).click();await v.getByRole('button',{name:'Save changes',exact:true}).click();await expect(v.getByText('Changes saved.',{exact:true})).toBeVisible();await v.getByRole('link',{name:'Opportunities',exact:true}).click();await v.getByRole('button',{name:'Request Helper at Service Morning',exact:true}).click();await expect(v.getByText('Requested — this is not a confirmed assignment.',{exact:true})).toBeVisible();
    }
    await c.goto(base+'/edit');await c.getByRole('checkbox',{name:'Enable Volunteer Fairness and Priority Credits',exact:true}).check();await expect(c.getByRole('checkbox',{name:'Enable Volunteer Fairness and Priority Credits',exact:true})).toBeChecked();
    await c.goto(base+'/scheduling');await c.getByRole('checkbox',{name:/Service Morning/}).check();await c.getByRole('button',{name:'Generate proposed schedule',exact:true}).click();await expect(c.getByRole('heading',{name:'Proposed assignments',exact:true})).toBeVisible();await expect(c.getByText('Optimal for the documented objectives.',{exact:false})).toBeVisible();
    expect((await c.request.get(root+'/fairness')).ok()).toBeTruthy();const before=await(await c.request.get(root+'/fairness')).json();expect(before.balances.map(b=>b.balance)).toEqual([0,0]);
    await c.getByRole('checkbox',{name:'I approve this proposed schedule and its unfilled positions',exact:true}).check();await c.getByRole('button',{name:'Publish approved schedule',exact:true}).click();await expect(c.getByRole('heading',{name:'Published run',exact:true})).toBeVisible();
    const credits=await(await c.request.get(root+'/fairness')).json();expect(credits.balances.map(b=>b.balance).sort()).toEqual([0,1]);
    await c.goto(base+'/reports?tab=fairness');await expect(c.getByRole('heading',{name:'Priority credit distribution',exact:true})).toBeVisible();await expect(c.getByRole('heading',{name:'Credit transaction history',exact:true})).toBeVisible();
    const published=await(await c.request.get(root+'/scheduling/published')).json();expect(published.assignments).toHaveLength(1);const winner=published.assignments[0].volunteer_id;
    await v.goto(base+'/portal?profile='+winner+'&tab=My+Assignments');await expect(v.getByText('Confirmed',{exact:true})).toBeVisible();await expect(v.getByRole('heading',{name:'Service Morning · Helper',exact:true})).toBeVisible();
    expect((await v.request.get(root+'/fairness')).status()).toBe(403);
  }finally{await cc.close();await vc.close();}
});

test('recovery codes are shown once, reset the password and cannot be reused',async({page})=>{
  const person=account();await register(page,person);await expect(page.getByRole('heading',{name:'Welcome to Volunteer Desk'})).toBeVisible();await page.getByRole('link',{name:'Account security',exact:true}).click();await page.getByLabel(/^Current password/).fill(person.password);await page.getByRole('button',{name:'Generate new recovery codes',exact:true}).click();await expect(page.getByRole('heading',{name:'Save these recovery codes now'})).toBeVisible();const code=await page.locator('.recovery-codes code').first().textContent();await page.getByRole('button',{name:'I saved my codes · hide them'}).click();await expect(page.locator('.recovery-codes')).toHaveCount(0);await page.getByRole('button',{name:'Sign out',exact:true}).click();await page.getByRole('link',{name:'Forgot your password? Use a recovery code'}).click();
  const replacement=randomBytes(20).toString('hex');async function fill(){await expect(page.getByRole('heading',{name:'Recover your account',exact:true})).toBeVisible();await page.getByLabel(/^Email/).fill(person.email);await page.getByLabel('Recovery code',{exact:false}).fill(code);await page.getByLabel('New password',{exact:false}).first().fill(replacement);await page.getByLabel('Confirm new password',{exact:false}).fill(replacement);await expect(page.getByLabel(/^Email/)).toHaveValue(person.email);await page.getByRole('button',{name:'Reset password',exact:true}).click();}
  await fill();await expect(page.getByRole('status')).toContainText('Password reset.');await page.goto('/#/recover');await page.reload();await fill();await expect(page.getByRole('alert')).toContainText('Unable to reset the password.');await page.goto('/#/login');await page.getByLabel(/^Email/).fill(person.email);await page.getByLabel(/^Password/).fill(replacement);await page.getByRole('button',{name:'Sign in',exact:true}).click();await expect(page.getByRole('heading',{name:'Your organizations'})).toBeVisible();
});

for(const [device,width,height] of [['mobile',390,844],['tablet',820,1180]]){
  test(`import and invitation tools remain usable on ${device}`,async({page})=>{
    await page.setViewportSize({width,height});await register(page,account());const org=await organization(page);await page.goto(`/#/organizations/${org}/imports`);await expect(page.getByRole('heading',{name:'Import volunteers',exact:true})).toBeVisible();await expect(page.getByLabel('Volunteer spreadsheet',{exact:true})).toBeVisible();expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBeTruthy();await page.goto(`/#/organizations/${org}/invitations`);await expect(page.getByRole('button',{name:'Generate invitation',exact:true})).toBeVisible();await page.getByLabel('Invitation label',{exact:false}).focus();await expect(page.getByLabel('Invitation label',{exact:false})).toBeFocused();expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBeTruthy();
  });
}
