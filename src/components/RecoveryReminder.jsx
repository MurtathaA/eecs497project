import {useEffect,useState} from 'react';
import {Link,useLocation} from 'react-router-dom';
import {useResource} from '../api/resources.jsx';
import {useAuth} from '../auth/Auth.jsx';
export default function RecoveryReminder(){
 const auth=useAuth();return auth.status==='authenticated'?<Reminder key={auth.user.id}/>:null;
}
function Reminder(){
 const location=useLocation(),resource=useResource('/api/auth/recovery-codes'),[deferred,setDeferred]=useState(false);
 useEffect(()=>{const refresh=()=>resource.retry();window.addEventListener('recovery-codes-changed',refresh);return()=>window.removeEventListener('recovery-codes-changed',refresh);},[]);
 if(deferred||resource.data?.remaining!==0||location.pathname==='/account/security')return null;
 return <aside className="notice" aria-label="Account recovery reminder"><strong>Protect your account</strong><p>Recovery codes help you sign in if you forget your password. Save them somewhere safe. Each code works once. If you lose both your password and codes, recovery may be unavailable.</p><Link className="button" to={`/account/security?next=${encodeURIComponent(location.pathname+location.search)}`}>Set up recovery codes</Link><button onClick={()=>setDeferred(true)}>Remind me later</button></aside>;
}
