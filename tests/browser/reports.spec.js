import { randomBytes } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { test, expect } from '@playwright/test';

async function api(page,path,method='GET',body) {
  return page.evaluate(async({path,method,body}) => {
    const headers={'Content-Type':'application/json','Idempotency-Key':crypto.randomUUID()};
    if (method !== 'GET') headers['X-CSRFToken']=(await(await fetch('/api/auth/csrf')).json()).csrf_token;
    const response=await fetch(path,{method,headers,...(body===undefined ? {} : {body:JSON.stringify(body)})});
    const result=response.status===204 ? null : await response.json();
    if (!response.ok) throw new Error(`${response.status}: ${JSON.stringify(result)}`);
    return result;
  },{path,method,body});
}

async function setup(page) {
  const email=`reports-${randomBytes(10).toString('hex')}@example.invalid`,password=randomBytes(24).toString('hex');
  await page.goto('/#/register');
  await page.getByLabel(/^Name/).fill('Report Owner');await page.getByLabel(/^Email/).fill(email);
  await page.getByLabel(/^Password/).fill(password);await page.getByLabel(/^Confirm password/).fill(password);
  await page.getByRole('button',{name:'Create Account',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Welcome to Volunteer Desk'})).toBeVisible();
  const {organization}=await api(page,'/api/organizations','POST',{name:'Reporting Community',timezone:'UTC'});
  const base=`/organizations/${organization.id}`,root=`/api${base}`;
  await page.goto(`/#${base}/reports`);
  await expect(page.getByRole('heading',{name:'Reports and Statistics',exact:true})).toBeVisible();
  await expect(page.getByRole('heading',{name:'No events in this reporting period'})).toBeVisible();
  return {base,root,email,password};
}

async function seed(page,context) {
  const {root}=context,volunteers=[];
  for (const name of ['=Spreadsheet Person','Second Volunteer','No assignments']) {
    const {volunteer}=await api(page,`${root}/volunteers`,'POST',{name,email:`${randomBytes(8).toString('hex')}@example.invalid`});
    volunteers.push(volunteer);
  }
  for (const v of volunteers.slice(0,2)) await api(page,`${root}/volunteers/${v.id}/availability`,'PATCH',{
    revision:v.revision,weekly:Array.from({length:7},(_,weekday)=>({weekday,intervals:[{start_time:'08:00',end_time:'18:00'}]})),exceptions:[]});
  const {group}=await api(page,`${root}/groups`,'POST',{name:'Together Group',member_ids:volunteers.slice(0,2).map(v=>v.id)});
  const events=[];
  for (const [index,name,count,status] of [[0,'Reports Dinner',3,'open'],[1,'Unstaffed Clinic',2,'open'],[2,'Cancelled Preview',9,'cancelled']]) {
    events.push((await api(page,`${root}/events`,'POST',{name,date:`2099-07-${15+index}`,start_time:'09:00',end_time:'12:00',location:'Report Hall',status,
      ...(status==='cancelled'?{confirm_cancel:true}:{}),roles:[{name:'Serving',required_count:count}]})).event);
  }
  const {user}=await api(page,'/api/auth/me'),first=volunteers[0];
  const latest=(await api(page,`${root}/volunteers/${first.id}`)).volunteer;
  await api(page,`${root}/volunteers/${first.id}/access`,'PATCH',{revision:latest.revision,user_id:user.id,action:'grant'});
  await api(page,`${root}/portal/profiles/${first.id}/requests`,'POST',{event_id:events[0].id,role_id:events[0].roles[0].id});
  const {draft}=await api(page,`${root}/scheduling/drafts`,'POST',{event_ids:[events[0].id]});
  await api(page,`${root}/scheduling/drafts/${draft.id}/publish`,'POST',{revision:draft.revision,approve:true});
  await page.reload();
  await expect(card(page,'Staffing coverage')).toHaveText('40%');
  return {...context,volunteers,events,group};
}

const card=(page,label)=>page.locator('.report-screen .stat-card').filter({has:page.getByText(label,{exact:true})}).locator('strong');
const tab=(page,name)=>page.getByRole('navigation',{name:'Report sections'}).getByRole('button',{name,exact:true}).click();
const filters=page=>page.getByText('Event, volunteer, and communication filters',{exact:true}).click();

test('a newly registered owner can use all empty reports and export without provider credentials',async({page},info)=>{
  const {base}=await setup(page);
  await expect(card(page,'Total volunteers')).toHaveText('0');await expect(card(page,'Staffing coverage')).toHaveText('N/A');
  for (const name of ['Events','Volunteers','Fairness','Notifications']) {
    await tab(page,name);
    await expect(page.getByRole('button',{name:'Download CSV',exact:true})).toBeEnabled();
    await expect(page.getByRole('alert')).toHaveCount(0);
  }
  await expect(page.getByRole('heading',{name:'No notification activity in this selection'})).toBeVisible();
  const waiting=page.waitForEvent('download');await page.getByRole('button',{name:'Download CSV',exact:true}).click();
  const download=await waiting,path=info.outputPath(download.suggestedFilename());await download.saveAs(path);
  const csv=await readFile(path,'utf8');expect(csv).toContain('Reporting Community');expect(csv).toContain('All time');
  expect(download.suggestedFilename()).toContain('notifications-all-time.csv');
  await page.setViewportSize({width:390,height:844});await tab(page,'Overview');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:info.outputPath('reports-mobile.png'),fullPage:true});
  await expect(page.getByRole('link',{name:'Reports',exact:true})).toBeVisible();
});

test('staffing, participation, fairness and detail links show saved publication data',async({page})=>{
  const data=await seed(page,await setup(page));
  await expect(card(page,'Unfilled staffing slots')).toHaveText('3');await expect(card(page,'Published assignments')).toHaveText('2');
  await expect(card(page,'Unique volunteers assigned')).toHaveText('2');
  await expect(page.getByRole('figure',{name:'Staffing coverage by event date'})).toBeVisible();
  await expect(page.getByRole('link',{name:'Unstaffed Clinic',exact:true})).toBeVisible();
  await tab(page,'Events');await page.getByRole('link',{name:'Reports Dinner',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Reports Dinner · Event report',exact:true})).toBeVisible();
  await expect(page.getByRole('cell',{name:'66.67%',exact:true})).toBeVisible();
  await expect(page.getByRole('cell',{name:'100% (1/1)',exact:true})).toBeVisible();
  await page.getByRole('link',{name:'Open event',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Reports Dinner',exact:true})).toBeVisible();
  await page.goto(`/#${data.base}/reports?tab=volunteers`);
  await page.getByRole('link',{name:'=Spreadsheet Person',exact:true}).click();
  await expect(page.getByRole('heading',{name:'=Spreadsheet Person · Volunteer report'})).toBeVisible();
  await expect(card(page,'Published assignments')).toHaveText('1');await expect(card(page,'Scheduled hours')).toHaveText('3');
  await expect(page.getByRole('heading',{name:'Current availability, qualifications, and communication preferences'})).toBeVisible();
  await page.getByRole('button',{name:'Reset all filters',exact:true}).click();await tab(page,'Fairness');
  await expect(card(page,'Average assignments')).toHaveText('0.67');await expect(card(page,'Median assignments')).toHaveText('1');
  await expect(card(page,'No assignments')).toHaveText('1');
  await expect(page.getByText('Priority credits: Disabled · historical balances preserved.',{exact:true})).toBeVisible();
  await expect(page.getByRole('columnheader',{name:'Currently matched requests',exact:true})).toBeVisible();
  await expect(page.getByRole('columnheader',{name:'Past unmatched requests (not rejected)',exact:true})).toBeVisible();
  const bar=page.getByRole('img').first();await bar.focus();await expect(bar).toBeFocused();
  expect(await bar.getAttribute('aria-label')).toMatch(/Volunteers/);
});

test('date, event, group, volunteer and position filters retain explicit coverage scope and reset correctly',async({page})=>{
  const data=await seed(page,await setup(page));
  await page.getByLabel('Reporting period').selectOption('7');await page.getByRole('button',{name:'Apply report filters',exact:true}).click();
  await expect(card(page,'Staffing coverage')).toHaveText('N/A');await expect(card(page,'Total volunteers')).toHaveText('3');
  await page.getByLabel('Reporting period').selectOption('custom');
  await page.getByLabel(/^From date/).fill('2099-07-15');await page.getByLabel(/^Through date/).fill('2099-07-15');
  await page.getByRole('button',{name:'Apply report filters',exact:true}).click();await expect(card(page,'Staffing coverage')).toHaveText('66.67%');
  await filters(page);await page.getByLabel('Volunteer group',{exact:true}).selectOption(data.group.id);
  await page.getByRole('button',{name:'Apply report filters',exact:true}).click();await expect(card(page,'Total volunteers')).toHaveText('2');
  await page.getByLabel('Individual volunteer').selectOption(data.volunteers[0].id);
  await page.getByRole('button',{name:'Apply report filters',exact:true}).click();await expect(card(page,'Published assignments')).toHaveText('1');
  await expect(card(page,'Staffing coverage')).toHaveText('66.67%');
  await page.getByLabel('Individual event').selectOption(data.events[0].id);
  await page.getByLabel('Position',{exact:true}).selectOption(data.events[0].roles[0].id);
  await page.getByRole('button',{name:'Apply report filters',exact:true}).click();await expect(card(page,'Unfilled staffing slots')).toHaveText('1');
  await page.getByRole('button',{name:'Reset all filters',exact:true}).click();
  await expect(card(page,'Total volunteers')).toHaveText('3');await expect(card(page,'Staffing coverage')).toHaveText('40%');
});

test('notification reporting separates simulation, recipients and attempts and opens persisted delivery details',async({page})=>{
  const data=await seed(page,await setup(page));
  const payload={type:'custom_announcement',subject:'Reports Communication',message:'Hello {volunteer_name}',channels:['email'],recipients:{volunteer_ids:data.volunteers.slice(0,2).map(v=>v.id)}};
  const {notification}=await api(page,`${data.root}/notifications`,'POST',payload);
  const reviewed=await api(page,`${data.root}/notifications/preview`,'POST',payload);
  await api(page,`${data.root}/notifications/${notification.id}/send`,'POST',{revision:notification.revision,confirm:true,preview_token:reviewed.preview_token});
  const before=await api(page,`${data.root}/notifications/${notification.id}`);
  await tab(page,'Notifications');await expect(card(page,'Notifications created')).toHaveText('1');
  await expect(card(page,'Notification recipients')).toHaveText('2');await expect(card(page,'Delivery attempts')).toHaveText('2');
  await expect(card(page,'Provider accepted')).toHaveText('0');await expect(card(page,'Confirmed deliveries')).toHaveText('0');
  await expect(card(page,'Simulated deliveries')).toHaveText('2');await expect(card(page,'Live recipient acceptance rate')).toHaveText('N/A');
  expect(await api(page,`${data.root}/notifications/${notification.id}`)).toEqual(before);
  await page.getByRole('link',{name:'Reports Communication',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Reports Communication',exact:true})).toBeVisible();
  await expect(page.getByText(/Custom Announcement · Simulated/)).toBeVisible();
});

test('CSV exports and printable reports include all filtered rows rather than only the visible page',async({page},info)=>{
  const data=await seed(page,await setup(page));
  for (let day=1;day<=27;day++) await api(page,`${data.root}/events`,'POST',{name:`Export Event ${String(day).padStart(2,'0')}`,date:`2099-08-${String(day).padStart(2,'0')}`,start_time:'09:00',end_time:'10:00',location:'Export Hall',roles:[{name:'Help',required_count:1}]});
  await page.goto(`/#${data.base}/reports?tab=events`);
  await expect(page.getByRole('status').filter({hasText:'30 rows'})).toBeVisible();
  const waiting=page.waitForEvent('download');await page.getByRole('button',{name:'Download CSV',exact:true}).click();
  const download=await waiting,path=info.outputPath(download.suggestedFilename());await download.saveAs(path);
  expect(await readFile(path,'utf8')).toContain('Export Event 27');
  await page.goto(`/#${data.base}/reports?tab=volunteers`);
  const volunteers=page.waitForEvent('download');await page.getByRole('button',{name:'Download CSV',exact:true}).click();
  const v=await volunteers,vpath=info.outputPath(v.suggestedFilename());await v.saveAs(vpath);
  expect(await readFile(vpath,'utf8')).toContain("'=Spreadsheet Person");
  await page.goto(`/#${data.base}/reports?tab=events`);
  await page.evaluate(()=>{window.__reportPrints=0;window.print=()=>{window.__reportPrints+=1;};});
  await page.getByRole('button',{name:'Print / Save PDF',exact:true}).click();
  await expect.poll(()=>page.evaluate(()=>window.__reportPrints)).toBe(1);
  expect(await page.locator('.report-print').textContent()).toContain('Export Event 27');
  await page.emulateMedia({media:'print'});
  await expect(page.getByRole('complementary',{name:'Coordinator navigation'})).toBeHidden();
  await expect(page.locator('.report-print').getByRole('heading',{name:'Reporting Community · Events report'})).toBeVisible();
  await expect(page.locator('.report-print').getByText('All time',{exact:false})).toBeVisible();
  await expect(page.locator('.report-print')).toContainText('Generated');
  await page.emulateMedia({media:'screen'});
});

test('report errors are actionable and independent owners cannot view or export another organization',async({page,browser,baseURL})=>{
  const data=await seed(page,await setup(page));
  await page.goto(`/#${data.base}/reports?period=custom&date_from=2099-07-20&date_to=2099-07-10`);
  await expect(page.getByRole('alert')).toContainText('end date must follow');
  await expect(page.getByRole('alert')).toBeFocused();
  await page.getByRole('button',{name:'Reset all filters',exact:true}).click();await expect(card(page,'Staffing coverage')).toHaveText('40%');
  const context=await browser.newContext({baseURL});
  try {
    const other=await context.newPage();await setup(other);
    await other.goto(`/#${data.base}/reports`);await expect(other.getByRole('alert')).toContainText('do not have access');
    const status=await other.evaluate(async path=>(await fetch(path)).status,`${data.root}/reports/volunteers/export.csv`);
    expect(status).toBe(404);
  } finally {await context.close();}
});
