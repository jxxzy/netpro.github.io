import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {mkdtemp,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {spawn} from 'node:child_process';

const port=18766;
const base=`http://127.0.0.1:${port}/`;
const setupToken='role-browser-owner-token-long-enough-123456789';
const dataDir=await mkdtemp(`${tmpdir()}/netpro-role-uat-`);
const server=spawn('python',['-m','messenger.server'],{
  cwd:process.cwd(),
  env:{...process.env,PORT:String(port),DATA_DIR:dataDir,COOKIE_SECURE:'0',NETPRO_SETUP_TOKEN:setupToken,
    NETPRO_NVIDIA_API_KEY:'',NETPRO_DRIVE_FOLDER_ID:'',NETPRO_DRIVE_CLIENT_ID:'',
    NETPRO_DRIVE_CLIENT_SECRET:'',NETPRO_DRIVE_REFRESH_TOKEN:''},
  stdio:['ignore','ignore','ignore']
});

let browser;
const errors=[];
try{
  let ready=false,last='';
  for(let i=0;i<60;i++){
    try{
      const response=await fetch(new URL('health',base),{signal:AbortSignal.timeout(1000)});
      if(response.ok){ready=true;break}
      last='HTTP '+response.status;
    }catch(error){last=error.message}
    await new Promise(resolve=>setTimeout(resolve,250));
  }
  assert.equal(ready,true,`Messenger server did not start: ${last}`);

  browser=await chromium.launch();
  const user=await browser.newContext({viewport:{width:390,height:844}});
  const admin=await browser.newContext({viewport:{width:1280,height:900}});
  const owner=await browser.newContext({viewport:{width:1280,height:900}});
  const userPage=await user.newPage();
  const adminPage=await admin.newPage();
  const ownerPage=await owner.newPage();
  for(const page of [userPage,adminPage,ownerPage])page.on('pageerror',error=>errors.push(error.message));

  async function register(page,username,name){
    await page.goto(base);
    await page.getByRole('button',{name:'Buat akun baru',exact:true}).click();
    await page.getByLabel('Username',{exact:true}).fill(username);
    await page.getByLabel('Nama',{exact:true}).fill(name);
    await page.getByLabel('Password',{exact:true}).fill('role-test-password-123');
    await page.getByRole('button',{name:'Daftar',exact:true}).click();
    await page.locator('#workspace').waitFor({state:'visible',timeout:10000});
  }
  async function dashboard(page,role){
    const button=page.viewportSize().width<=730?'#mobile-dashboard':'#dashboard';
    await page.locator(button).click();
    await page.waitForFunction(expected=>document.querySelector('#dashboard-content')?.dataset.role===expected,role,{timeout:10000});
    await page.getByRole('heading',{name:'Dashboard '+({user:'User',admin:'Admin',superadmin:'Superadmin'}[role]),exact:true}).waitFor();
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2));
  }
  async function apiStatus(page,path,method='GET',payload){
    return page.evaluate(async({path,method,payload})=>{
      const options={method,headers:{'X-NetPro':'1'}};
      if(payload!==undefined){options.headers['Content-Type']='application/json';options.body=JSON.stringify(payload)}
      return (await fetch(path,options)).status;
    },{path,method,payload});
  }

  await register(userPage,'roleuserqa','Role User');
  await register(adminPage,'roleadminqa','Role Admin Candidate');
  await register(ownerPage,'roleownerqa','Role Owner');

  await dashboard(userPage,'user');
  await userPage.getByRole('heading',{name:'Hak akses role',exact:true}).waitFor();
  const userCapabilities=await userPage.evaluate(async()=>await (await fetch('/api/role-capabilities')).json());
  assert.ok(userCapabilities.capabilities.includes('private_chat'));
  assert.ok(userCapabilities.capabilities.includes('live_location'));
  assert.ok(userCapabilities.capabilities.includes('ucok_ai_text_image_audio_video'));
  assert.ok(!userCapabilities.capabilities.includes('user_directory'));
  assert.equal(await userPage.getByRole('heading',{name:'Aktivitas saya',exact:true}).count(),1);
  assert.equal(await userPage.getByRole('heading',{name:'Pengelolaan akun',exact:true}).count(),0);
  assert.equal(await userPage.getByRole('heading',{name:'Kesehatan sistem',exact:true}).count(),0);
  assert.equal(await apiStatus(userPage,'/api/admin/users'),403);
  assert.equal(await apiStatus(userPage,'/api/admin/network'),403);
  assert.equal(await apiStatus(userPage,'/api/admin/config'),403);

  await dashboard(ownerPage,'user');
  await ownerPage.getByRole('button',{name:'Aktivasi Superadmin',exact:true}).click();
  await ownerPage.getByLabel('Kode setup Superadmin').fill(setupToken);
  await ownerPage.getByRole('button',{name:'Aktifkan Superadmin',exact:true}).click();
  await ownerPage.waitForFunction(()=>document.querySelector('#dashboard-content')?.dataset.role==='superadmin',{timeout:10000});
  await ownerPage.getByRole('heading',{name:'Dashboard Superadmin',exact:true}).waitFor();
  await ownerPage.getByRole('heading',{name:'Pengelolaan akun',exact:true}).waitFor();
  await ownerPage.getByRole('heading',{name:'Kesehatan sistem',exact:true}).waitFor();
  await ownerPage.getByRole('heading',{name:'Investigasi percakapan',exact:true}).waitFor();
  await ownerPage.getByRole('heading',{name:'Pengelolaan grup',exact:true}).waitFor();
  await ownerPage.getByRole('heading',{name:'Hak akses role',exact:true}).waitFor();
  await ownerPage.getByRole('heading',{name:'Konfigurasi sistem',exact:true}).waitFor();
  await ownerPage.getByRole('heading',{name:'Monitoring sesi aktif',exact:true}).waitFor();
  await ownerPage.getByRole('button',{name:'Konfigurasi sistem',exact:true}).waitFor();
  await ownerPage.getByRole('button',{name:'Tambah akun',exact:true}).waitFor();
  await ownerPage.getByRole('button',{name:'Backup database terenkripsi',exact:true}).waitFor();
  await ownerPage.getByRole('button',{name:'Verifikasi Google Drive',exact:true}).waitFor();
  await ownerPage.getByRole('button',{name:'Test TURN Server',exact:true}).waitFor();
  assert.equal(await apiStatus(ownerPage,'/api/admin/network'),200);
  assert.equal(await apiStatus(ownerPage,'/api/admin/audit'),200);
  assert.equal(await apiStatus(ownerPage,'/api/admin/config'),200);
  assert.equal(await apiStatus(ownerPage,'/api/admin/sessions'),200);
  assert.equal(await apiStatus(ownerPage,'/api/admin/audit/export'),200);
  assert.equal(await apiStatus(ownerPage,'/api/admin/config','POST',{registration_enabled:false,session_days:14}),200);
  const closedConfig=await ownerPage.evaluate(async()=>await (await fetch('/api/admin/config')).json());
  assert.equal(closedConfig.settings.registration_enabled,false);
  assert.equal(closedConfig.settings.session_days,14);
  assert.equal(await apiStatus(ownerPage,'/api/admin/config','POST',{registration_enabled:true,session_days:7}),200);

  const adminRow=ownerPage.locator('.dash-user').filter({hasText:'@roleadminqa'});
  await adminRow.getByRole('button',{name:'Jadikan Admin',exact:true}).waitFor();
  ownerPage.once('dialog',dialog=>dialog.accept());
  await adminRow.getByRole('button',{name:'Jadikan Admin',exact:true}).click();
  await adminRow.getByRole('button',{name:'Cabut Admin',exact:true}).waitFor();
  assert.equal((await ownerPage.evaluate(async()=>await (await fetch('/api/admin/users?q=roleadminqa')).json())).users[0].role,'admin');
  const adminId=(await ownerPage.evaluate(async()=>await (await fetch('/api/admin/users?q=roleadminqa')).json())).users[0].id;
  assert.equal(await apiStatus(ownerPage,'/api/admin/users/'+adminId,'POST',{action:'edit_username',username:'roleadminqa2'}),200);
  assert.equal((await ownerPage.evaluate(async()=>await (await fetch('/api/admin/users?q=roleadminqa2')).json())).users[0].username,'roleadminqa2');

  await adminPage.reload();
  await adminPage.locator('#workspace').waitFor({state:'visible',timeout:10000});
  await dashboard(adminPage,'admin');
  await adminPage.getByRole('heading',{name:'Hak akses role',exact:true}).waitFor();
  const adminCapabilities=await adminPage.evaluate(async()=>await (await fetch('/api/role-capabilities')).json());
  assert.ok(adminCapabilities.capabilities.includes('user_suspend_activate'));
  assert.ok(!adminCapabilities.capabilities.includes('system_configuration'));
  await adminPage.getByRole('heading',{name:'Pengelolaan akun',exact:true}).waitFor();
  assert.equal(await adminPage.getByRole('heading',{name:'Kesehatan sistem',exact:true}).count(),0);
  assert.equal(await adminPage.getByRole('heading',{name:'Investigasi percakapan',exact:true}).count(),0);
  assert.equal(await adminPage.getByRole('button',{name:'Tambah akun',exact:true}).count(),0);
  assert.equal(await apiStatus(adminPage,'/api/admin/users'),200);
  assert.equal(await apiStatus(adminPage,'/api/admin/network'),403);
  assert.equal(await apiStatus(adminPage,'/api/admin/config'),403);
  assert.equal(await apiStatus(adminPage,'/api/admin/sessions'),403);
  assert.equal(await apiStatus(adminPage,'/api/admin/users/1','POST',{action:'grant_admin'}),403);
  assert.equal(await apiStatus(adminPage,'/api/admin/users/1','POST',{action:'edit_username',username:'blocked_edit'}),403);

  const userRow=adminPage.locator('.dash-user').filter({hasText:'@roleuserqa'});
  await userRow.getByRole('button',{name:'Nonaktifkan akun',exact:true}).waitFor();
  adminPage.once('dialog',dialog=>dialog.accept());
  await userRow.getByRole('button',{name:'Nonaktifkan akun',exact:true}).click();
  await userRow.getByRole('button',{name:'Aktifkan akun',exact:true}).waitFor();
  adminPage.once('dialog',dialog=>dialog.accept());
  await userRow.getByRole('button',{name:'Aktifkan akun',exact:true}).click();

  ownerPage.once('dialog',dialog=>dialog.accept());
  await adminRow.getByRole('button',{name:'Cabut Admin',exact:true}).click();
  await adminRow.getByRole('button',{name:'Jadikan Admin',exact:true}).waitFor();
  await adminPage.reload();
  await adminPage.locator('#workspace').waitFor({state:'visible',timeout:10000});
  await dashboard(adminPage,'user');
  assert.equal(await adminPage.getByRole('heading',{name:'Pengelolaan akun',exact:true}).count(),0);
  assert.equal(await apiStatus(adminPage,'/api/admin/users'),403);
  assert.deepEqual(errors,[]);
  console.log('PASS three-role browser UAT: User, Admin, Superadmin dashboard visibility, promotion, revocation, moderation and server RBAC');
}finally{
  await browser?.close();
  if(server.exitCode===null){const ended=new Promise(resolve=>server.once('exit',resolve));server.kill('SIGTERM');await ended}
  await rm(dataDir,{recursive:true,force:true});
}
