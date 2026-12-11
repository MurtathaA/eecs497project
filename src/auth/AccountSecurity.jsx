import { useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useAuth } from './Auth.jsx';
import { useResource, ResourceState } from '../api/resources.jsx';
import { PageHeading, Field, FormError } from '../components/UI.jsx';

export function AccountSecurity() {
  const [params]=useSearchParams();
  const candidate=params.get("next");
  const next=candidate?.startsWith("/organizations")||candidate?.startsWith("/join?")?candidate:"/organizations";
  const { client } = useAuth(), status = useResource('/api/auth/recovery-codes');
  const [password,setPassword] = useState(''), [codes,setCodes] = useState([]), [error,setError] = useState(''), [busy,setBusy] = useState(false);
  const pending = useRef(false);
  async function generate(event) {
    event.preventDefault(); if (pending.current) return;
    pending.current=true;setBusy(true);setError('');setCodes([]);
    try { const result=await client.request('/api/auth/recovery-codes',{method:'POST',body:{password}});setCodes(result.codes);status.retry();window.dispatchEvent(new Event("recovery-codes-changed")); }
    catch (failure) { setError(failure.message); }
    finally {setPassword('');setBusy(false);pending.current=false;}
  }
  return <><PageHeading title="Account security">Recovery codes let you reset a forgotten password without email or text messages.</PageHeading><Link to={next}>Continue to your workspace or invitation</Link><FormError error={error}/>
    <section className="panel"><ResourceState resource={status}><p>You have {status.data?.remaining} unused recovery codes.</p></ResourceState><p>Save your codes somewhere secure outside this account. Each code can be used once. Generating a new set immediately invalidates all older codes.</p><p>If you lose both your password and your recovery codes, Volunteer Desk cannot restore access. A coordinator cannot reset your global account.</p>
      <form onSubmit={generate}><Field label="Current password" required><input type="password" autoComplete="current-password" maxLength={128} value={password} onChange={e=>setPassword(e.target.value)} required disabled={busy}/></Field><button className="primary" disabled={busy}>{busy?'Generating…':'Generate new recovery codes'}</button></form>
    </section>
    {codes.length>0&&<section className="panel" aria-live="polite"><h2>Save these recovery codes now</h2><p>These codes are displayed only when issued. Treat them like passwords.</p><ul className="recovery-codes">{codes.map(code=><li key={code}><code>{code}</code></li>)}</ul><button onClick={()=>{const url=URL.createObjectURL(new Blob([codes.join('\n')+'\n'],{type:'text/plain'}));const a=document.createElement('a');a.href=url;a.download='volunteer-desk-recovery-codes.txt';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}}>Download recovery codes</button><button onClick={async()=>{try{await navigator.clipboard.writeText(codes.join("\n"));}catch{setError("Copy was unavailable. Use Download recovery codes instead.");}}}>Copy recovery codes</button><button onClick={()=>setCodes([])}>I saved my codes · hide them</button></section>}
  </>;
}

export function RecoverAccount() {
  const {client}=useAuth();
  const [form,setForm]=useState({email:'',code:'',password:'',password_confirmation:''}),[error,setError]=useState(''),[busy,setBusy]=useState(false),[done,setDone]=useState(false);
  const pending=useRef(false);
  async function submit(event) {
    event.preventDefault();if(pending.current)return;pending.current=true;setBusy(true);setError('');
    try {await client.request('/api/auth/recover',{method:'POST',body:form});setDone(true);}
    catch(failure){setError(failure.status===429?'Too many attempts. Wait before trying again.':failure.message);}
    finally{setForm(f=>({...f,code:'',password:'',password_confirmation:''}));setBusy(false);pending.current=false;}
  }
  return <section className="panel login-panel"><PageHeading title="Recover your account">Use one of your saved single-use recovery codes.</PageHeading><FormError error={error}/>{done?<p role="status">Password reset. Existing sessions have been signed out. <Link to="/login">Sign in with your new password</Link></p>:<form onSubmit={submit}>
    {[['email','Email','email','username'],['code','Recovery code','text','off'],['password','New password','password','new-password'],['password_confirmation','Confirm new password','password','new-password']].map(([key,label,type,auto])=><Field key={key} label={label} required><input type={type} autoComplete={auto} value={form[key]} required maxLength={key==='email'?320:key==='code'?100:128} minLength={key.startsWith('password')?12:undefined} disabled={busy} onChange={e=>setForm({...form,[key]:e.target.value})}/></Field>)}<button className="primary" disabled={busy}>{busy?'Resetting…':'Reset password'}</button>
  </form>}<p>No recovery codes? If you also lost your password, account recovery is unavailable. Contact your coordinator about a new account and profile invitation.</p><Link to="/login">Back to sign in</Link></section>;
}

export function JoinOrganization() {
  const auth=useAuth(),navigate=useNavigate(),[params]=useSearchParams();
  const [token,setToken]=useState(params.get('code')||''),[error,setError]=useState(''),[busy,setBusy]=useState(false);const pending=useRef(false);
  async function join(event){event.preventDefault();if(pending.current)return;pending.current=true;setBusy(true);setError('');try{const result=await auth.client.request('/api/invitations/accept',{method:'POST',body:{token:token.trim()}});setToken('');navigate(`/organizations/${result.organization_id}/portal`,{replace:true});}catch(failure){setError(failure.message);}finally{setBusy(false);pending.current=false;}}
  const query=token?`?join=${encodeURIComponent(token)}`:'';
  return <section className="panel login-panel"><PageHeading title="Join an organization">An invitation grants access to the organization and profiles chosen by your coordinator.</PageHeading><p>Keep invitation codes private. Volunteer Desk does not verify email addresses or send invitations.</p><FormError error={error}/>{auth.status==='authenticated'?<form onSubmit={join}><Field label="Invitation code" required><input value={token} maxLength={100} autoComplete="off" required onChange={e=>setToken(e.target.value)} disabled={busy}/></Field><p>Joining as {auth.user.display_name}.</p><button className="primary" disabled={busy}>{busy?'Joining…':'Accept invitation'}</button></form>:<><p>Sign in or create an account to accept this invitation.</p><Link className="button primary" to={`/login${query}`}>Sign in to join</Link><Link className="button" to={`/register${query}`}>Create account to join</Link></>}</section>;
}
