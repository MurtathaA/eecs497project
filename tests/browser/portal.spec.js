import {test,expect} from '@playwright/test';
async function login(page,email){
 await page.goto('/#/login');await page.getByRole('textbox',{name:'Email',exact:true}).fill(email);
 await page.getByLabel(/^Password/).fill(process.env.VD_E2E_PASSWORD);await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Your organizations'})).toBeVisible();
}
test('coordinator grants access, volunteer requests and edits availability, coordinator publishes, volunteer sees confirmation',async({browser,baseURL})=>{
 test.setTimeout(60000);
 const coordinator=await browser.newContext({baseURL}),volunteer=await browser.newContext({baseURL});
 try{
  const c=await coordinator.newPage(),v=await volunteer.newPage();await login(c,'portal-coordinator@example.invalid');await login(v,'portal-volunteer@example.invalid');
  await v.goto('/#/organizations/portal-org/portal');await expect(v.getByText(/No profile access has been granted/)).toBeVisible();
  await c.goto('/#/organizations/portal-org/volunteers/portal-profile');
  await c.getByLabel('Organization member',{exact:true}).selectOption('portal-volunteer');await c.getByRole('button',{name:'Grant profile access',exact:true}).click();
  await expect(c.getByRole('button',{name:'Revoke access for portal-volunteer',exact:true})).toBeVisible();
  await v.reload();await expect(v.getByRole('heading',{name:'Portal Volunteer · Portal Organization',exact:true})).toBeVisible();
  await v.getByRole('link',{name:'Opportunities',exact:true}).click();
  await v.getByRole('button',{name:'Request Serving at Community Breakfast',exact:true}).click();
  await expect(v.getByText('Requested — this is not a confirmed assignment.',{exact:true})).toBeVisible();
  await v.getByRole('link',{name:'My Requests',exact:true}).click();
  await v.getByRole('button',{name:'Withdraw request for Community Breakfast',exact:true}).click();
  await v.getByRole('button',{name:'Confirm withdrawal',exact:true}).click();
  await expect(v.getByText('Withdrawn',{exact:true})).toBeVisible();
  await v.getByRole('link',{name:'Opportunities',exact:true}).click();
  await v.getByRole('button',{name:'Request Serving at Community Breakfast',exact:true}).click();
  await expect(v.getByText('Requested — this is not a confirmed assignment.',{exact:true})).toBeVisible();
  await v.getByRole('link',{name:'My Availability',exact:true}).click();
  await v.getByLabel('Monday interval 1 end',{exact:true}).fill('17:00');
  await v.getByRole('button',{name:'Save changes',exact:true}).click();await expect(v.getByText('Changes saved.',{exact:true})).toBeVisible();
  await c.goto('/#/organizations/portal-org/events/portal-event');
  await expect(c.getByText('Volunteer requests',{exact:true})).toBeVisible();await expect(c.getByText(/Portal Volunteer · Serving · requested/)).toBeVisible();
  await c.getByRole('link',{name:'Scheduling',exact:true}).click();
  await c.getByRole('checkbox',{name:/Community Breakfast/}).check();await c.getByRole('button',{name:'Generate proposed schedule',exact:true}).click();
  await expect(c.getByRole('heading',{name:'Proposed assignments',exact:true})).toBeVisible();
  await c.getByRole('checkbox',{name:'I approve this proposed schedule and its unfilled positions',exact:true}).check();
  await c.getByRole('button',{name:'Publish approved schedule',exact:true}).click();await expect(c.getByRole('heading',{name:'Published run',exact:true})).toBeVisible();
  await v.getByRole('link',{name:'My Assignments',exact:true}).click();await v.reload();
  await expect(v.getByRole('heading',{name:'Community Breakfast · Serving',exact:true})).toBeVisible();
  await expect(v.getByText('Confirmed',{exact:true})).toBeVisible();
  expect(await v.evaluate(async()=> (await fetch('/api/organizations/portal-org/portal/profiles/portal-other')).status)).toBe(404);
  await c.goto('/#/organizations/portal-org/volunteers/portal-profile');await c.getByRole('button',{name:'Revoke access for portal-volunteer',exact:true}).click();
  await c.getByRole('button',{name:'Confirm revocation',exact:true}).click();
  await expect(c.getByRole('button',{name:'Revoke access for portal-volunteer',exact:true})).toHaveCount(0);
  await v.reload();await expect(v.getByText(/No profile access has been granted/)).toBeVisible();
 }finally{await coordinator.close();await volunteer.close();}
});
