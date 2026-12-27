'use strict';
const input=document.getElementById('code');
async function login(){
 try{const r=await fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({code:input.value.trim()})});
 if(!r.ok)throw Error('登入碼無效，請核對執行中的服務。');
 location.replace('/');
 }catch(e){document.getElementById('error').textContent=e.message}
}
document.getElementById('go').onclick=login;
input.onkeydown=e=>{if(e.key==='Enter')login()};
