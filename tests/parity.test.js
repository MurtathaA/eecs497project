import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {emptyOrganization} from '../src/state/model.js';
import {generateSchedule} from '../src/state/scheduling.js';
const cases=JSON.parse(readFileSync(new URL('./fixtures/scheduling-parity.json',import.meta.url)));
test('shared Python/prototype scheduling policy fixtures',()=>{
  for(const fixture of cases){
    const org=emptyOrganization({id:'parity',name:'Parity'});
    org.volunteers=fixture.people.map(p=>({id:p.id,name:p.id,status:'Active',preferredRoles:[],qualifications:p.tags,availability:{weekly:Array.from({length:7},(_,day)=>({id:`${p.id}-${day}`,day,startTime:'08:00',endTime:'18:00'})),exceptions:[]}}));
    org.schedulingGroups=fixture.groups.map((members,i)=>({id:`g${i}`,name:'Together',memberVolunteerIds:members,rule:'required-together'}));
    org.events=fixture.events.map(e=>({...e,name:e.id,date:'2099-06-01',startTime:'09:00',endTime:'12:00',status:'Open',excludedEventIds:[],roles:e.roles.map(r=>({...r,name:r.id,requiredQualifications:r.tags,eligibility:'',description:''}))}));
    const result=generateSchedule(org,org.events.map(e=>e.id),{today:'2099-06-01',now:new Date('2099-06-01T08:00:00Z')});
    assert.deepEqual(result.assignments.map(a=>[a.eventId,a.roleId,a.volunteerId]).sort(),fixture.expected.toSorted(),fixture.name);
  }
});
