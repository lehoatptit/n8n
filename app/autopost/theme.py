"""Khung trang, kiểu dáng và script của portal (không dùng tài nguyên ngoài)."""

ICONS = {
    "home": "M3 11l9-8 9 8v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z",
    "bulb": "M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z",
    "film": "M4 4h16v16H4zM8 4v16M16 4v16M4 9h4M4 15h4M16 9h4M16 15h4",
    "calendar": "M4 6h16v15H4zM4 10h16M8 3v5M16 3v5",
    "image": "M4 4h16v16H4zM4 17l5-5 4 4 3-3 4 4M9 9h.01",
    "gear": "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2",
    "list": "M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01",
    "eye": "M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
    "check": "M4 12l5 5L20 6",
    "spark": "M12 3l2 6 6 2-6 2-2 6-2-6-6-2 6-2zM19 3v4M21 5h-4",
    "mic": "M12 3a3 3 0 0 0-3 3v5a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5 11a7 7 0 0 0 14 0M12 18v3",
    "user": "M12 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM4 21c0-4 3.5-6 8-6s8 2 8 6",
    "users": "M9 5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7zM2 20c0-3.500 3-5 7-5s7 1.500 7 5M16 5a3.500 3.500 0 0 1 0 7M18 15c2.500.5 4 2 4 5",
    "shield": "M12 3l8 3v6c0 5-3.500 8-8 9-4.500-1-8-4-8-9V6zM9 12l2 2 4-4",
    "inbox": "M4 13l3-8h10l3 8v6H4zM4 13h5l1 2h4l1-2h5",
}

SHELL = """<!doctype html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>__TITLE__ · Oneplatform - All in one solution !</title>
<style>
:root{--bg:#f3f4fb;--card:#fff;--text:#111827;--muted:#64748b;--line:#e4e7f2;--input:#f8fafc;--brand:#6366f1;--shadow:0 8px 30px rgba(30,27,75,.08)}
@media (prefers-color-scheme:dark){:root{--bg:#090c17;--card:#121829;--text:#e8ebf5;--muted:#93a0bd;--line:#232c46;--input:#0d1221;--brand:#818cf8;--shadow:0 10px 34px rgba(0,0,0,.35)}}
*{box-sizing:border-box}html{scroll-behavior:smooth}
body{margin:0;font:15px/1.55 system-ui,Segoe UI,Roboto,sans-serif;color:var(--text);background:var(--bg) radial-gradient(1100px 500px at 90% -10%,rgba(147,51,234,.14),transparent) fixed}
a{color:var(--brand)}svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round;flex:none}
.layout{display:grid;grid-template-columns:248px minmax(0,1fr);min-height:100vh}
aside{display:flex;flex-direction:column;gap:4px;padding:20px 14px;position:sticky;top:0;height:100vh;color:#fff;overflow-y:auto;background:linear-gradient(175deg,#0f1235,#312e81 50%,#6b21a8)}
.brand{display:flex;gap:12px;align-items:center;padding:0 6px 20px;color:#fff;text-decoration:none}
.brand i{display:grid;place-items:center;width:42px;height:42px;border-radius:13px;font-style:normal;background:linear-gradient(135deg,#6366f1,#db2777);box-shadow:0 8px 24px rgba(219,39,119,.45);animation:beat 3s ease-in-out infinite}
.brand b{display:block;font-size:19px}.brand small{color:#c7d2fe;font-size:10.5px;letter-spacing:.8px}
aside nav{display:contents}aside nav a{display:flex;gap:12px;align-items:center;color:#dbe0ff;text-decoration:none;padding:11px 12px;border-radius:12px;transition:background .2s,transform .2s}
aside nav a:hover{background:rgba(255,255,255,.1);transform:translateX(4px);color:#fff}
aside nav a.here{color:#fff;font-weight:600;background:linear-gradient(90deg,rgba(99,102,241,.75),rgba(219,39,119,.45));box-shadow:0 8px 20px rgba(0,0,0,.25)}
aside em,.tab em{margin-left:auto;font-style:normal;font-size:11px;font-weight:700;min-width:20px;text-align:center;padding:1px 6px;border-radius:99px;background:#f43f5e;color:#fff}
aside form{margin-top:auto}aside form button{width:100%;font:inherit;color:#fff;cursor:pointer;padding:10px;border-radius:12px;background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.22);white-space:nowrap}
aside form button:hover{background:rgba(255,255,255,.18)}
main{padding:22px 28px 40px;max-width:1280px;width:100%;margin:0 auto;min-width:0}
.top{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:20px}
h1{margin:0;font-size:27px;letter-spacing:-.4px}h2{font-size:16px;margin:0}.top div{display:flex;gap:8px;flex-wrap:wrap}
.card{background:var(--card);border:1px solid var(--line);border-radius:18px;padding:18px;margin-bottom:18px;box-shadow:var(--shadow);min-width:0;animation:rise .45s both;scroll-margin-top:12px}
.card>header{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:14px}.card.warn{border-left:4px solid #f59e0b}
.cols{display:grid;grid-template-columns:minmax(0,1.7fr) minmax(0,1fr);gap:18px;align-items:start}.cols.even{grid-template-columns:repeat(2,minmax(0,1fr))}
.cols.detail{grid-template-columns:minmax(0,340px) minmax(0,1fr)}.sticky{position:sticky;top:16px}
.pipeline{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:22px;margin-bottom:20px}
.node{position:relative;display:grid;gap:2px;padding:16px;border-radius:18px;background:var(--card);border:1px solid var(--line);box-shadow:var(--shadow);text-decoration:none;color:var(--muted);transition:transform .2s,border-color .2s;animation:rise .5s both}
.node:nth-child(2){animation-delay:.06s}.node:nth-child(3){animation-delay:.12s}.node:nth-child(4){animation-delay:.18s}.node:nth-child(5){animation-delay:.24s}
.node:hover{transform:translateY(-4px);border-color:var(--brand)}.node b{font-size:32px;line-height:1.1;color:var(--text)}
.node.hot{background:linear-gradient(140deg,#4f46e5,#9333ea 60%,#db2777);border-color:transparent;color:#e0e7ff}.node.hot b{color:#fff}
.node:not(:last-child):after{content:"›";position:absolute;right:-16px;top:50%;translate:0 -50%;font-size:22px;color:var(--muted);animation:nudge 1.6s ease-in-out infinite}
.bar{height:8px;border-radius:9px;background:var(--line);overflow:hidden}.bar u{display:block;height:100%;border-radius:9px;background:linear-gradient(90deg,#4f46e5,#db2777);animation:grow .9s ease both;transform-origin:left}
.meter{display:grid;grid-template-columns:1fr auto;gap:6px;margin-bottom:14px}.meter .bar{grid-column:1/-1}
.checks{list-style:none;margin:12px 0 0;padding:0}.checks li{display:flex;gap:10px;padding:6px 0}.checks li:before{content:"!";flex:none;width:20px;height:20px;border-radius:50%;display:grid;place-items:center;font-size:12px;font-weight:700;background:rgba(245,158,11,.18);color:#f59e0b}
.checks li.done:before{content:"✓";background:rgba(16,185,129,.18);color:#10b981}.checks a{color:var(--text);text-decoration:none}.checks a:hover{color:var(--brand)}
.todo,.jobs,.timeline{list-style:none;margin:0;padding:0}
.todo li{display:flex;gap:12px;align-items:center;flex-wrap:wrap;padding:12px 0;border-bottom:1px solid var(--line)}.todo li>div:first-child{flex:1;min-width:180px}li:last-child{border-bottom:0!important}
.title{font-weight:600;text-decoration:none;color:var(--text)}.title:hover{color:var(--brand)}
.job{padding:12px 0;border-bottom:1px solid var(--line)}.jobhead,.timeline li{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.timeline li{padding:9px 0 9px 16px;border-left:2px solid var(--line);position:relative}.timeline li:before{content:"";position:absolute;left:-6px;width:10px;height:10px;border-radius:50%;background:var(--brand)}
.timeline li.err:before{background:#ef4444}.timeline li.err span{color:#ef4444}.logs li span{flex:1;min-width:160px;overflow-wrap:anywhere}time{font-variant-numeric:tabular-nums;color:var(--muted);font-size:13px}
.actions{display:flex;flex-wrap:wrap;gap:8px;align-items:center}.actions:not(:empty){margin-top:8px}.todo .actions{margin:0}
.stepper{display:flex;list-style:none;margin:0 0 14px;padding:0;overflow-x:auto}
.stepper li{flex:1;min-width:76px;text-align:center;position:relative;color:var(--muted);font-size:12px}
.stepper li:not(:first-child):before{content:"";position:absolute;top:14px;right:calc(50% + 18px);width:calc(100% - 36px);height:3px;border-radius:3px;background:var(--line)}
.stepper li.done:before,.stepper li.now:before{background:linear-gradient(90deg,#4f46e5,#9333ea)}
.stepper i{display:grid;place-items:center;width:30px;height:30px;margin:0 auto 4px;border-radius:50%;font-style:normal;font-weight:700;background:var(--line)}
.stepper .done i{background:#4f46e5;color:#fff}.stepper .now{color:var(--text);font-weight:600}.stepper .now i{background:linear-gradient(135deg,#6366f1,#db2777);color:#fff;animation:ping 1.8s infinite}
.stepper .bad{color:#ef4444}.stepper .bad i{background:#ef4444}
.badge{display:inline-block;font-size:12px;font-weight:600;padding:2px 10px;border-radius:99px;background:rgba(148,163,184,.2);white-space:nowrap}
.badge.ok{background:rgba(16,185,129,.16);color:#10b981}.badge.warn{background:rgba(245,158,11,.18);color:#d97706}.badge.bad{background:rgba(239,68,68,.15);color:#ef4444}
.badge.info{background:rgba(14,165,233,.16);color:#0ea5e9}.badge.busy{background:rgba(99,102,241,.18);color:var(--brand);animation:pulse 1.3s infinite}
.pf{display:inline-block;font-size:11.5px;font-weight:700;padding:2px 9px;border-radius:7px;color:#fff;background:#64748b;margin-right:4px}
.pf.facebook{background:#1877f2}.pf.instagram{background:linear-gradient(45deg,#f59e0b,#e1306c,#833ab4)}.pf.tiktok{background:#111827;border:1px solid #374151}.pf.youtube{background:#ff0033}
.toolbar{display:flex;align-items:flex-start;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:16px}.tabs{display:flex;gap:6px;flex-wrap:wrap}
.tab{display:flex;gap:7px;align-items:center;padding:7px 14px;border-radius:99px;border:1px solid var(--line);background:var(--card);color:var(--text);text-decoration:none;font-size:13.5px;transition:transform .15s,border-color .2s}
.tab:hover{transform:translateY(-2px);border-color:var(--brand)}.tab.here{background:linear-gradient(120deg,#4f46e5,#9333ea);border-color:transparent;color:#fff}.tab em{background:rgba(148,163,184,.3);color:inherit}
.search input{min-width:230px;margin:0}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:16px;margin-bottom:18px}
.tile{display:grid;gap:6px;align-content:start;background:var(--card);border:1px solid var(--line);border-radius:16px;padding:10px;text-decoration:none;color:var(--text);min-width:0;transition:transform .2s,box-shadow .2s;animation:rise .45s both}
.tile:hover{transform:translateY(-5px);box-shadow:0 18px 40px rgba(79,70,229,.25)}.tile strong{overflow-wrap:anywhere;font-size:14px}
.thumb{display:grid;place-items:center;aspect-ratio:9/13;border-radius:11px;overflow:hidden;color:#a5b4fc;background:linear-gradient(145deg,#1e1b4b,#312e81)}.thumb.short{aspect-ratio:16/10}.thumb video{width:100%;height:100%;object-fit:cover}.thumb svg{width:38px;height:38px}
.empty{text-align:center;padding:26px 12px;color:var(--muted)}.empty svg{width:44px;height:44px;opacity:.6;animation:float 3.5s ease-in-out infinite}.empty p{margin:8px 0 12px}.empty .btn{display:inline-block}
label{display:block;font-weight:600;font-size:13px;margin-bottom:12px}label.row{display:flex;gap:8px;align-items:center;font-weight:400}
input[type=text],input[type=password],input[type=number],input[type=search],input[type=datetime-local],select,textarea{display:block;width:100%;margin-top:5px;padding:11px 13px;border-radius:11px;border:1px solid var(--line);background:var(--input);color:var(--text);font:inherit;transition:border-color .2s,box-shadow .2s}
input:focus,textarea:focus,select:focus{outline:0;border-color:var(--brand);box-shadow:0 0 0 4px rgba(99,102,241,.22)}
input[type=file]{display:block;margin-top:8px;max-width:100%}.drop{border:2px dashed var(--line);border-radius:14px;padding:22px;text-align:center}.drop input{margin:10px auto 0}.drop.over{border-color:var(--brand);background:rgba(99,102,241,.08)}
fieldset{border:1px solid var(--line);border-radius:14px;margin:0 0 12px;padding:12px}small{display:block;color:var(--muted);font-weight:400;font-size:12.5px}.muted{color:var(--muted)}label small.muted,.meter small{display:inline}
.btn{font:inherit;font-size:14px;cursor:pointer;border-radius:11px;border:1px solid var(--line);background:var(--card);color:var(--text);padding:9px 15px;text-decoration:none;transition:transform .15s,box-shadow .25s,border-color .2s}
.btn:hover{transform:translateY(-2px);border-color:var(--brand)}.btn:active{transform:scale(.96)}.btn:disabled{opacity:.55;cursor:wait}
.btn.primary{background:linear-gradient(120deg,#4f46e5,#9333ea 60%,#db2777);color:#fff;border:0;box-shadow:0 6px 18px rgba(147,51,234,.32)}.btn.danger{color:#ef4444;border-color:rgba(239,68,68,.4)}
.inline{display:inline-flex;gap:6px;align-items:center;flex-wrap:wrap;margin:0}.inline input[type=datetime-local]{width:auto;margin:0;padding:8px}
.when{display:flex;flex-wrap:wrap;gap:10px;align-items:end}.when label{margin:0}.or{margin:10px 0;color:var(--muted);font-size:13px}.inline input[type=text]{width:240px;max-width:100%;margin:0;padding:8px 11px}details{margin-top:6px}summary{cursor:pointer;font-size:13px;color:var(--brand)}.caption{white-space:pre-wrap;overflow-wrap:anywhere;margin:6px 0}details .btn{margin-top:6px}
video{max-width:100%}.tiles.wide{grid-template-columns:repeat(auto-fill,minmax(260px,1fr))}.voice audio{width:100%;height:38px}.voice.using{border-color:#10b981;box-shadow:0 0 0 2px rgba(16,185,129,.35)}.search select{width:auto;margin:0}.search.inline input{width:200px;min-width:0}.search.inline{flex-wrap:wrap}.card>video{display:block;width:100%;max-height:72vh;border-radius:13px;background:#000}progress{width:100%;margin-bottom:10px;accent-color:var(--brand)}
.alert{padding:10px 13px;border-radius:11px;background:rgba(239,68,68,.12);overflow-wrap:anywhere}.bad{color:#ef4444}
.spinner{width:22px;height:22px;border-radius:50%;border:3px solid var(--line);border-top-color:var(--brand);animation:spin .8s linear infinite}.spinner.big{width:52px;height:52px;border-width:5px;margin:auto}.making{text-align:center;padding:40px 10px}
.masonry{columns:2 380px;column-gap:18px}.masonry .card{break-inside:avoid;animation:none}
.secret{display:flex;gap:6px;align-items:end}.secret input{flex:1}.test{border-top:1px dashed var(--line);padding-top:12px}.result{display:block;font-size:13px;margin-top:6px;overflow-wrap:anywhere}.result.ok{color:#10b981}.result.bad{color:#ef4444}
.who{margin:auto 0 8px;padding:10px 12px 0;border-top:1px solid rgba(255,255,255,.16);overflow-wrap:anywhere}.who b{display:block}.who small{color:#c7d2fe}.who+form{margin-top:0}
.matrix{width:100%;border-collapse:collapse}.matrix th,.matrix td{text-align:left;padding:10px 8px;border-bottom:1px solid var(--line)}.matrix th:not(:first-child),.matrix td:not(:first-child){text-align:center;width:24%}.matrix .group th{text-align:left!important;color:var(--brand);font-size:13px;padding-top:18px}.matrix input{width:20px;height:20px;accent-color:var(--brand)}
.savebar{position:sticky;bottom:0;padding:12px 0;text-align:right;background:linear-gradient(transparent,var(--bg) 40%)}
.loading{position:fixed;top:0;left:0;height:3px;width:35%;z-index:20;background:linear-gradient(90deg,#4f46e5,#db2777,#22d3ee);animation:slidebar 1.6s ease-in-out infinite}
.toast{position:fixed;top:16px;right:16px;max-width:min(420px,90vw);z-index:30;color:#fff;background:linear-gradient(120deg,#059669,#10b981);padding:13px 18px;border-radius:13px;box-shadow:0 14px 34px rgba(0,0,0,.3);animation:slide .35s both,fade .4s 6s forwards}
.toast.error{background:linear-gradient(120deg,#b91c1c,#ef4444);animation:slide .35s both}
dialog{border:1px solid var(--line);border-radius:18px;padding:22px;width:min(400px,90vw);background:var(--card);color:var(--text);box-shadow:0 30px 80px rgba(0,0,0,.45)}
dialog.picker{width:min(960px,94vw);max-height:88vh;overflow:auto}dialog.picker>div{display:block;margin:0}dialog.picker>button{float:right}dialog[open]{animation:rise .25s both}dialog::backdrop{background:rgba(5,8,20,.65);backdrop-filter:blur(4px)}#ask div{display:flex;justify-content:flex-end;gap:10px;margin-top:18px}
@keyframes rise{from{opacity:0;transform:translateY(14px)}}@keyframes slide{from{opacity:0;transform:translateX(30px)}}@keyframes fade{to{opacity:0;visibility:hidden}}
@keyframes pulse{50%{opacity:.45}}@keyframes spin{to{transform:rotate(360deg)}}@keyframes beat{50%{transform:scale(1.08)}}@keyframes grow{from{transform:scaleX(0)}}
@keyframes float{50%{transform:translateY(-6px)}}@keyframes nudge{50%{transform:translateX(3px)}}@keyframes ping{0%{box-shadow:0 0 0 0 rgba(139,92,246,.6)}100%{box-shadow:0 0 0 12px rgba(139,92,246,0)}}
@keyframes slidebar{0%{left:-35%}100%{left:100%}}
@media (max-width:980px){.cols,.cols.even,.cols.detail{grid-template-columns:minmax(0,1fr)}.sticky{position:static;order:2}.card>video{max-height:60vh}.pipeline{grid-template-columns:repeat(auto-fit,minmax(100px,1fr));gap:10px}.node{padding:12px}.node:after{display:none}}
@media (max-width:760px){.layout{display:block}aside{flex-direction:row;align-items:center;height:auto;overflow-x:auto;padding:9px;z-index:10}.brand{padding:0}.brand span{display:none}aside nav a{white-space:nowrap;padding:8px 11px}aside form{margin:0}.who{display:none}main{padding:16px 13px}.search input{min-width:0}}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
</style></head><body__REFRESH__>__LOADING____TOAST__
<div class="layout"><aside><a class="brand" href="/portal"><i>▶</i><span><b>Oneplatform</b><small>All in one solution !</small></span></a><nav>__NAV__</nav>
__WHO__<form method="post" action="/portal/logout"><button>Đăng xuất</button></form></aside>
<main><div class="top"><h1>__TITLE__</h1><div>__TOP__</div></div>__BODY__</main></div>
<dialog id="ask"><h2>Xác nhận</h2><p></p><div><button type="button" class="btn" value="no">Quay lại</button><button type="button" class="btn primary" value="yes">Đồng ý</button></div></dialog>
<script>
let dirty=false;document.addEventListener('input',()=>dirty=true);
const ask=document.getElementById('ask');let pending=null,by=null;
ask.addEventListener('click',e=>{const v=e.target.value;if(!v)return;ask.close();if(v==='yes'&&pending){pending.dataset.ok='1';pending.requestSubmit(by)}pending=by=null});
document.querySelectorAll('form[method=post]').forEach(f=>f.addEventListener('submit',e=>{
 const q=e.submitter?.dataset.confirm||f.dataset.confirm;
 if(q&&!f.dataset.ok){e.preventDefault();pending=f;by=e.submitter;ask.querySelector('p').textContent=q;ask.showModal();return}
 setTimeout(()=>f.querySelectorAll('button.btn:not([type=button])').forEach(b=>b.disabled=true),0)}));
document.addEventListener('play',e=>{if(e.target.tagName==='AUDIO')document.querySelectorAll('audio').forEach(a=>{if(a!==e.target)a.pause()})},true);
document.querySelectorAll('[data-price]').forEach(i=>i.addEventListener('input',()=>{const v=(i.value*i.dataset.price||0).toFixed(2);i.parentElement.querySelector('.cost').textContent=v;i.form.dataset.confirm='Gửi cho MUSE? Phí khoảng '+v+' USD.'}));
document.querySelectorAll('.eye').forEach(b=>b.onclick=()=>{const i=b.previousElementSibling,s=i.type==='password';i.type=s?'text':'password';b.textContent=s?'Ẩn':'Hiện'});
document.querySelectorAll('[data-test]').forEach(b=>b.onclick=async()=>{const o=b.nextElementSibling;b.disabled=true;o.className='result';o.textContent='Đang kiểm tra…';
 try{const d=await(await fetch('/portal/test/'+b.dataset.test,{method:'POST'})).json();o.className='result '+(d.ok?'ok':'bad');o.textContent=d.message||d.error}
 catch(e){o.className='result bad';o.textContent='Không gọi được máy chủ'}b.disabled=false});
document.querySelectorAll('.drop').forEach(d=>{const i=d.querySelector('input');
 d.ondragover=e=>{e.preventDefault();d.classList.add('over')};d.ondragleave=()=>d.classList.remove('over');
 d.ondrop=e=>{e.preventDefault();d.classList.remove('over');i.files=e.dataTransfer.files}});
document.querySelectorAll('form[data-upload]').forEach(f=>f.addEventListener('submit',e=>{e.preventDefault();
 const file=f.file.files[0],bar=f.querySelector('progress'),btn=f.querySelector('button');if(!file)return;
 if(file.size>200e6){alert('File lớn hơn 200 MB');return}
 const q=new URLSearchParams({name:file.name});if(f.caption){q.set('caption',f.caption.value);if(f.ai.checked)q.set('ai','1')}
 const x=new XMLHttpRequest();x.open('PUT',f.dataset.upload+'?'+q);btn.disabled=true;bar.hidden=false;
 x.upload.onprogress=p=>{if(p.lengthComputable)bar.value=p.loaded*100/p.total};
 x.onload=()=>{let d={};try{d=JSON.parse(x.responseText)}catch(e){}
  if(x.status===201){location.href=d.next}else{alert(d.error||('Tải lên lỗi '+x.status));btn.disabled=false;bar.hidden=true}};
 x.onerror=()=>{alert('Mất kết nối khi tải lên');btn.disabled=false};x.send(file)}));
if(document.body.dataset.refresh)setInterval(()=>{const playing=[...document.querySelectorAll('.card>video')].some(v=>!v.paused);
 if(!dirty&&!playing&&!ask.open&&!document.hidden)location.reload()},5000);
const link=document.querySelector('[data-picker]');
if(link){const box=document.createElement('dialog');box.className='picker';box.innerHTML='<button type="button" class="btn">Đóng</button><h2>Chọn giọng đọc</h2><div></div>';document.body.append(box);
 const area=box.querySelector('div');
 const load=async url=>{area.innerHTML='<div class="making"><div class="spinner big"></div></div>';
  try{const page=new DOMParser().parseFromString(await(await fetch(url)).text(),'text/html'),part=page.getElementById('voice-picker');
   if(!part){location.href=url;return}area.replaceChildren(part)}catch(e){area.textContent='Không tải được danh sách giọng.'}};
 link.onclick=e=>{e.preventDefault();box.showModal();load(link.href)};
 box.firstElementChild.onclick=()=>box.close();box.addEventListener('close',()=>box.querySelectorAll('audio').forEach(a=>a.pause()));
 box.addEventListener('click',e=>{const a=e.target.closest('a[href^="/portal/voices"]');if(a){e.preventDefault();load(a.href)}});
 box.addEventListener('submit',e=>{const f=e.target;if(f.method==='get'){e.preventDefault();load('/portal/voices?'+new URLSearchParams(new FormData(f)));return}
  if(dirty&&!confirm('Các ô cấu hình chưa lưu sẽ mất. Vẫn đổi giọng?')){e.preventDefault();return}
  const back=document.createElement('input');back.type='hidden';back.name='back';back.value='settings';f.append(back)});}
</script></body></html>"""
