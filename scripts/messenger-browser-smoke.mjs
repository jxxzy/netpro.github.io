import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {mkdtemp,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {spawn} from 'node:child_process';

const port=18765;
const base=`http://127.0.0.1:${port}/`;
const dataDir=await mkdtemp(`${tmpdir()}/netpro-messenger-uat-`);
const server=spawn('python',['-m','messenger.server'],{
  cwd:process.cwd(),
  env:{...process.env,PORT:String(port),DATA_DIR:dataDir,COOKIE_SECURE:'0',
    NETPRO_NVIDIA_API_KEY:'',NETPRO_DRIVE_FOLDER_ID:'',NETPRO_DRIVE_CLIENT_ID:'',
    NETPRO_DRIVE_CLIENT_SECRET:'',NETPRO_DRIVE_REFRESH_TOKEN:''},
  stdio:['ignore','ignore','pipe']
});
let browser,context,secondContext;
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

  browser=await chromium.launch({headless:true});
  context=await browser.newContext({viewport:{width:390,height:844}});
  const page=await context.newPage();
  secondContext=await browser.newContext({viewport:{width:390,height:844}});
  const secondPage=await secondContext.newPage();
  const errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  secondPage.on('pageerror',error=>errors.push(error.message));

  const username='qa'+Date.now().toString(36).slice(-10);
  const peerUsername='peer'+Date.now().toString(36).slice(-9);
  const password='qa-mobile-password-123';
  await page.goto(base);
  await page.getByRole('button',{name:'Buat akun baru',exact:true}).click();
  await page.getByLabel('Username',{exact:true}).fill(username);
  await page.getByLabel('Nama',{exact:true}).fill('Mobile QA');
  await page.getByLabel('Password',{exact:true}).fill(password);
  await page.getByRole('button',{name:'Daftar',exact:true}).click();
  await page.locator('#workspace').waitFor({state:'visible',timeout:10000});
  await page.locator('#mobile-nav').waitFor({state:'visible',timeout:5000});
  assert.equal(await page.locator('#mobile-nav').evaluate(element=>getComputedStyle(element).display),'grid');
  assert.equal(await page.locator('#connection-retry').isVisible(),false);
  const mobileLayout=await page.locator('#workspace').evaluate(node=>{
    const nav=document.querySelector('#mobile-nav');
    const chat=node.querySelector('.chat');
    return {
      navPosition:nav?getComputedStyle(nav).position:'missing',
      navZ:nav?Number(getComputedStyle(nav).zIndex):0,
      workspaceOverflow:getComputedStyle(node).overflow,
      chatDisplay:chat?getComputedStyle(chat).display:'missing',
      viewportHeight:window.innerHeight,
      workspaceHeight:Math.round(node.getBoundingClientRect().height)
    };
  });
  assert.equal(mobileLayout.navPosition,'fixed');
  assert.ok(mobileLayout.navZ>=200);
  assert.equal(mobileLayout.workspaceOverflow,'hidden');
  assert.ok(mobileLayout.workspaceHeight<=mobileLayout.viewportHeight-58);

  const closeModal=async()=>{
    if(await page.locator('#modal').isVisible()){
      await page.locator('#modal-close').click();
      await page.locator('#modal').waitFor({state:'hidden',timeout:3000});
    }
  };
  const waitForHeading=async expected=>{
    await page.waitForFunction(value=>document.querySelector('#dashboard-title')?.textContent===value,expected,{timeout:10000});
    assert.equal(await page.locator('#dashboard-title').innerText(),expected);
  };
  const checkModal=async(id,expected)=>{
    await closeModal();
    await page.locator(id).click();
    await page.locator('#modal-title').waitFor({state:'visible',timeout:5000});
    assert.equal(await page.locator('#modal-title').innerText(),expected);
    await closeModal();
  };

  await page.locator('#mobile-chat').click();
  await page.locator('#private-list').waitFor({state:'visible'});
  await secondPage.goto(base);
  await secondPage.getByRole('button',{name:'Buat akun baru',exact:true}).click();
  await secondPage.getByLabel('Username',{exact:true}).fill(peerUsername);
  await secondPage.getByLabel('Nama',{exact:true}).fill('Peer QA');
  await secondPage.getByLabel('Password',{exact:true}).fill(password);
  await secondPage.getByRole('button',{name:'Daftar',exact:true}).click();
  await secondPage.locator('#workspace').waitFor({state:'visible',timeout:10000});
  await page.locator('#search').fill('@'+peerUsername);
  await page.locator('#search-form button').click();
  await page.locator('#results .contact').waitFor({state:'visible',timeout:5000});
  await page.locator('#results .contact').click();
  await page.locator('#conversation').waitFor({state:'visible',timeout:8000});
  assert.equal(await page.locator('#workspace').evaluate(node=>node.classList.contains('focus-chat')),true);
  const privateMobileLayout=await page.evaluate(()=>{
    const rect=node=>{const b=node.getBoundingClientRect();return {x:b.x,right:b.right,height:b.height}};
    const back=rect(document.querySelector('#focus-chat'));
    const actions=[...document.querySelectorAll('#conversation .chat-header .actions button')].map(rect);
    const composer=rect(document.querySelector('#send-form'));
    const messages=rect(document.querySelector('#messages'));
    return {back,actions,composer,messages,scrollWidth:document.documentElement.scrollWidth,viewport:innerWidth};
  });
  assert.ok(privateMobileLayout.actions[0].x>=privateMobileLayout.back.right+120);
  assert.ok(privateMobileLayout.composer.height<=140);
  assert.ok(privateMobileLayout.messages.height>=120);
  assert.ok(privateMobileLayout.scrollWidth<=privateMobileLayout.viewport);
  const showCallSurface=async(dialogId,titleId,stateId)=>{
    await page.evaluate(({dialogId,titleId,stateId})=>{
      const dialog=document.querySelector(dialogId);
      document.querySelector(titleId).textContent=dialogId==='#call-dialog'?'Video call':'Video grup';
      document.querySelector(stateId).textContent='Memanggil…';
      dialog.showModal();
    },{dialogId,titleId,stateId});
    const layout=await page.locator(dialogId).evaluate(dialog=>{
      const r=dialog.getBoundingClientRect();
      return {open:dialog.open,width:Math.round(r.width),height:Math.round(r.height),viewportWidth:innerWidth,viewportHeight:innerHeight,scrollWidth:document.documentElement.scrollWidth};
    });
    assert.equal(layout.open,true);
    assert.ok(layout.width<=layout.viewportWidth);
    assert.ok(layout.height>=layout.viewportHeight-2);
    assert.ok(layout.scrollWidth<=layout.viewportWidth);
    const callPresentation=await page.locator(dialogId).evaluate(dialog=>{
      const privateCall=dialog.id==='call-dialog';
      const stage=dialog.querySelector(privateCall?'.videos':'#group-call-videos');
      const remote=dialog.querySelector(privateCall?'#remote-video':'#group-call-videos video:not([data-local="true"])');
      const local=dialog.querySelector(privateCall?'#local-video':'#group-call-videos video[data-local="true"]');
      const controls=dialog.querySelector('.actions');
      return {
        stageDisplay:stage?getComputedStyle(stage).display:'missing',
        stageOverflow:stage?getComputedStyle(stage).overflow:'missing',
        remotePosition:remote?getComputedStyle(remote).position:'missing',
        localPosition:local?getComputedStyle(local).position:'missing',
        controlsDisplay:controls?getComputedStyle(controls).display:'missing',
        controlsColumns:controls?getComputedStyle(controls).gridTemplateColumns:'missing'
      };
    });
    assert.notEqual(callPresentation.stageDisplay,'missing');
    assert.equal(callPresentation.controlsDisplay,'grid');
    assert.equal(callPresentation.controlsColumns.split(' ').length,4);
    if(dialogId==='#call-dialog'){
      assert.equal(callPresentation.remotePosition,'absolute');
      assert.equal(callPresentation.localPosition,'absolute');
    }
    await page.locator(dialogId).evaluate(dialog=>{
      if(dialog.open)dialog.close();
      dialog.removeAttribute('open');
    });
    await page.evaluate(()=>document.querySelectorAll('dialog').forEach(dialog=>{
      if(dialog.open)dialog.close();
      dialog.removeAttribute('open');
    }));
    await page.waitForTimeout(20);
  };
  await showCallSurface('#call-dialog','#call-title','#call-state');
  await showCallSurface('#group-call-dialog','#group-call-title','#group-call-state');
  const bubbleLayout=await page.evaluate(()=>{
    const destination=document.querySelector('#messages');
    const bubble=document.createElement('article');
    bubble.className='bubble';
    bubble.innerHTML='<small>Peer</small><p></p><div class="message-actions"><button>Reply</button><button>Reaction</button></div>';
    bubble.querySelector('p').textContent='Pesan panjang untuk memastikan bubble tetap nyaman di layar mobile tanpa horizontal overflow.';
    destination.append(bubble);
    const r=bubble.getBoundingClientRect();
    const result={right:Math.round(r.right),width:Math.round(r.width),viewport:innerWidth,scrollWidth:document.documentElement.scrollWidth};
    bubble.remove();
    return result;
  });
  assert.ok(bubbleLayout.right<=bubbleLayout.viewport);
  assert.ok(bubbleLayout.scrollWidth<=bubbleLayout.viewport);
  const mobileHeaderContract=await page.evaluate(()=>{
    const read=(selector,ids)=>{
      const root=document.querySelector(selector);
      const buttons=ids.map(id=>document.querySelector(id));
      return {
        layout:root?getComputedStyle(root).display:'missing',
        minHeight:root?parseFloat(getComputedStyle(root).minHeight):0,
        buttons:buttons.map(node=>node?{
          minHeight:parseFloat(getComputedStyle(node).minHeight),
          width:parseFloat(getComputedStyle(node).width),
          fontSize:getComputedStyle(node).fontSize
        }:null)
      };
    };
    return {
      group:read('#group-conversation .chat-header',['#group-audio-call','#group-video-call','#group-details','#group-find','#group-clear']),
      ai:read('#ai-conversation .ai-chat-header',['#ai-new-chat','#ai-options-toggle'])
    };
  });
  assert.equal(mobileHeaderContract.group.layout,'grid');
  assert.ok(mobileHeaderContract.group.minHeight>=112);
  assert.ok(mobileHeaderContract.group.buttons.every(button=>button&&button.minHeight>=44&&button.width>=44&&button.fontSize==='0px'));
  assert.ok(mobileHeaderContract.ai.buttons.every(button=>button&&button.minHeight>=44&&button.width>=44&&button.fontSize==='0px'));
  const composerLayout=await page.locator('#file').evaluate(input=>{
    const label=input.closest('.file-label');
    return {opacity:getComputedStyle(input).opacity,labelWidth:Math.round(label.getBoundingClientRect().width),viewport:window.innerWidth};
  });
  assert.equal(composerLayout.opacity,'0');
  assert.ok(composerLayout.labelWidth<=composerLayout.viewport);
  await page.locator('#focus-chat').click();
  assert.equal(await page.locator('#workspace').evaluate(node=>node.classList.contains('focus-chat')),false);

  await checkModal('#mobile-updates','Updates · 24 jam');
  await checkModal('#mobile-calls','Riwayat panggilan');
  await checkModal('#mobile-lms','NetPro LMS');
  await page.locator('#mobile-ai').click();
  await page.locator('#ai-conversation').waitFor({state:'visible',timeout:5000});
  assert.deepEqual(await page.locator('#mobile-nav button.active').evaluateAll(nodes=>nodes.map(node=>node.id)),['mobile-ai']);
  assert.equal(await page.locator('#ai-conversation h2').innerText(),'Ucok AI');
  assert.equal(await page.locator('#ai-text').isVisible(),true);
  assert.equal(await page.locator('#ai-consent').count(),0);
  assert.equal(await page.locator('#notice').innerText(),'');
  await page.locator('#mobile-chat').click();
  await page.locator('#private-list').waitFor({state:'visible'});
  await page.locator('#mobile-more').click();
  await page.locator('#modal-title').waitFor({state:'visible',timeout:5000});
  assert.equal(await page.locator('#modal-title').innerText(),'Menu lainnya');
  await page.getByRole('button',{name:'Buku kontak',exact:true}).click();
  await page.locator('#modal-title').waitFor({state:'visible',timeout:5000});
  assert.equal(await page.locator('#modal-title').innerText(),'Buku kontak');
  await closeModal();
  await page.locator('#mobile-more').click();
  await page.getByRole('button',{name:'Pengaturan',exact:true}).click();
  await page.locator('#dashboard-title').waitFor({state:'visible',timeout:5000});
  assert.equal(await page.locator('#dashboard-title').innerText(),'Pengaturan');
  await page.locator('#mobile-chat').click();
  await page.locator('#private-list').waitFor({state:'visible'});
  await page.locator('[data-inbox-filter="private"]').click();
  assert.equal(await page.locator('[data-inbox-filter="private"]').getAttribute('aria-pressed'),'true');
  await page.locator('[data-inbox-filter="group"]').click();
  await page.locator('#group-list').waitFor({state:'visible'});
  await page.locator('[data-inbox-filter="all"]').click();
  await page.locator('[data-inbox-filter="private"]').click();
  await page.locator('#private-list').waitFor({state:'visible'});

  await page.locator('#mobile-dashboard').click();
  await page.waitForFunction(expected=>document.querySelector('#dashboard-content')?.dataset.role==='user'&&document.querySelector('#dashboard-title')?.textContent===expected,'Dashboard User',{timeout:10000});
  await waitForHeading('Dashboard User');
  assert.deepEqual(await page.locator('#mobile-nav button.active').evaluateAll(nodes=>nodes.map(node=>node.id)),['mobile-dashboard']);
  assert.equal(await page.locator('#ai-conversation').isVisible(),false);
  const dashboardLayout=await page.locator('#dashboard-panel').evaluate(panel=>{
    const workspace=document.querySelector('#workspace');
    const p=panel.getBoundingClientRect(),w=workspace.getBoundingClientRect();
    return {panelHeight:Math.round(p.height),workspaceHeight:Math.round(w.height),panelBottom:Math.round(p.bottom),workspaceBottom:Math.round(w.bottom)};
  });
  assert.ok(dashboardLayout.panelHeight<=dashboardLayout.workspaceHeight);
  assert.ok(dashboardLayout.panelBottom<=dashboardLayout.workspaceBottom);
  await page.locator('#mobile-chat').click();
  await page.locator('#private-list').waitFor({state:'visible'});
  await page.locator('#mobile-dashboard').click();
  await page.locator('#dashboard-title').waitFor({state:'visible',timeout:8000});

  await page.reload();
  await page.locator('#workspace').waitFor({state:'visible',timeout:10000});
  assert.equal(await page.locator('#role-label').innerText(),'User');
  assert.equal(await page.locator('#mobile-nav').isVisible(),true);
  await page.locator('#mobile-updates').click();
  await page.locator('#modal-title').waitFor({state:'visible',timeout:5000});
  assert.equal(await page.locator('#modal-title').innerText(),'Updates · 24 jam');
  await closeModal();

  await page.setViewportSize({width:320,height:568});
  await page.locator('#mobile-chat').click();
  await page.locator('#private-list').waitFor({state:'visible'});
  const narrowLayout=await page.evaluate(()=>({
    scrollWidth:document.documentElement.scrollWidth,
    viewportWidth:window.innerWidth,
    navWidth:Math.round(document.querySelector('#mobile-nav').getBoundingClientRect().width),
    navPosition:getComputedStyle(document.querySelector('#mobile-nav')).position
  }));
  assert.ok(narrowLayout.scrollWidth<=narrowLayout.viewportWidth);
  assert.equal(narrowLayout.navWidth,narrowLayout.viewportWidth);
  assert.equal(narrowLayout.navPosition,'fixed');

  assert.deepEqual(errors,[]);
  console.log('PASS Messenger mobile bottom navigation, role dashboard toggle, session reload and console errors');
}finally{
  await secondContext?.close();
  await context?.close();
  await browser?.close();
  server.kill('SIGTERM');
  await new Promise(resolve=>setTimeout(resolve,200));
  await rm(dataDir,{recursive:true,force:true});
}
