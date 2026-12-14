'use strict';
const root=document.querySelector('#root'), userbox=document.querySelector('#user');let me,opts,detail,tab='Огляд',params=new URLSearchParams(location.hash.slice(1)),view='list',scroll=0,filtersOpen=false,importDraft=null,land=[],mapBounds=readMapBounds(params.get('map_view'));const E=x=>String(x??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));const el=id=>document.getElementById(id);const statuses=['Новий','В роботі','Чекаємо','Опрацьований','Нецікавий'];const stages=['Невідомо','Роботи не почались — підтверджено','Підготовчі роботи','Будується','Призупинено','Завершено/введено'];const colors=['#a0bbdd','#e26976','#e7bf75','#79c4a1','#aaa1b0'];
async function api(path,body){const r=await fetch('/api/'+path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const j=await r.json();if(!r.ok)throw Error(j.error||'Помилка');return j}function showError(e){let x=el('error');if(!x){x=document.createElement('p');x.id='error';root.prepend(x)}x.className='error';x.textContent=e.message||e}function bind(id,fn){const x=el(id);if(x)x.addEventListener('click',async ev=>{try{await fn(ev)}catch(e){showError(e)}})}function form(id,fn){const x=el(id);if(x)x.addEventListener('submit',async ev=>{ev.preventDefault();try{await fn(Object.fromEntries(new FormData(x)))}catch(e){showError(e)}})}function set(k,v){params.delete(k);for(const a of Array.isArray(v)?v:[v])if(a)params.append(k,a);params.delete('page');refresh()}function kv(k,v){return `<div class="kv">${E(k)}<b>${E(v||'Немає даних')}</b></div>`}function options(a,value){return a.map(v=>`<option ${String(v)===String(value)?'selected':''}>${E(v)}</option>`).join('')}function sel(k,title,values,multi=false){let v=params.getAll(k);return `<label>${E(title)}<select data-filter="${k}" ${multi?'multiple size="3"':''}><option value="" ${!v.length?'selected':''}>Усі</option>${values.map(x=>`<option value="${E(x)}" ${v.includes(String(x))?'selected':''}>${E(x)}</option>`).join('')}</select></label>`}function safeURL(s){try{let u=new URL(s);return ['http:','https:'].includes(u.protocol)?u.href:''}catch{return ''}}function badge(s){return `<span class="pill">${E(s)}</span>`}
const roleNames={manager:'Менеджер',leader:'Керівник',admin:'Адміністратор'};
const paths={all:'<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M3 9h18M9 9v11"/>',new:'<path d="M12 3 3 8l9 5 9-5-9-5ZM3 12l9 5 9-5M3 16l9 5 9-5"/>',mine:'<rect x="3" y="7" width="18" height="14" rx="3"/><path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M3 12h18"/>',today:'<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M7 3v4m10-4v4M3 10h18M8 15l3 3 5-5"/>',late:'<path d="M10.3 4.5 2.8 18a2 2 0 0 0 1.8 3h14.8a2 2 0 0 0 1.8-3L13.7 4.5a2 2 0 0 0-3.4 0ZM12 9v5m0 3v.1"/>',changes:'<path d="M3 12a9 9 0 1 0 3-6.7L3 8m0-5v5h5m4-1v5l3 2"/>',pin:'<path d="M20 10c0 5-8 11-8 11S4 15 4 10a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="2.7"/>',building:'<rect x="3" y="8" width="18" height="13" rx="2"/><path d="M3 8l9-5 9 5M8 21v-8h8v8M8 16h8"/>',factory:'<path d="M3 21V11l6-4v5l6-5v5l6-4v13H3ZM7 17h2m3 0h2m3 0h2"/>',search:'<circle cx="10.7" cy="10.7" r="6.7"/><path d="m16 16 5 5"/>',list:'<path d="M8 6h13M8 12h13M8 18h13M3 6h.1M3 12h.1M3 18h.1"/>',map:'<path d="m3 5 6-2 6 2 6-2v16l-6 2-6-2-6 2V5Zm6-2v16m6-14v16"/>'};
function icon(key){return `<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[key]||paths.all}</svg>`}
const queueItems=[['','Усі об’єкти','all'],['new','Нові','new'],['priority','Пріоритетні','pin'],['mine','Мої в роботі','mine'],['today','Перевірити сьогодні','today'],['late','Прострочено','late'],['changes','Зміни по моїх об’єктах','changes']];
const filterNames={feed:'З живого реєстру',added_month:'Місяць додавання',q:'Пошук',queue:'Черга',region:'Регіон',locality:'Населений пункт',category:'Тип',status:'Опрацювання',stage:'Стадія',sort:'Сортування',source:'Джерело',work_type:'Роботи',consequence:'Клас наслідків',type:'Документ',state:'Стан документа',no_coords:'Без координат',no_contact:'Без контакту',unknown_date:'Невідома дата',archived:'Архів',exclude_category:'Виключено',bbox:'Область карти',issued_from:'Дозвіл від',issued_to:'Дозвіл до',start_date_from:'Старт від',start_date_to:'Старт до',changed_from:'Зміни від',changed_to:'Зміни до',next_action_from:'Дія від',next_action_to:'Дія до'};
function badgeStatus(s){return `<span class="pill status-${statuses.indexOf(s)}">${E(s)}</span>`}
document.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){const field=document.querySelector('#search input');if(field){e.preventDefault();field.focus()}}});
async function boot(){try{me=await api('me');opts=await api('options');try{const outline=await fetch('/land.json').then(r=>r.ok?r.json():[]);land=Array.isArray(outline)?outline:[]}catch{};userbox.innerHTML=`<span class="muted">${E(me.name)} · ${E(roleNames[me.role]||me.role)}</span> <button id="logout">Вийти</button>`;bind('logout',async()=>{await api('logout',{});location.reload()});await refresh()}catch(e){form('login',async b=>{await api('login',b);location.reload()})}}
function navigateList(){detail=null;refresh().then(()=>window.scrollTo(0,scroll))}
async function refresh(){detail=null;history.replaceState(null,'','#'+params.toString());let d=await api('objects?'+params),saved=await api('filters');root.innerHTML=`<div class="workspace"><aside class="sidebar glass"><span class="eyebrow">НАВІГАЦІЯ</span><div class="queues">${queueItems.map(([k,t,i])=>`<button data-queue="${k}" class="${(params.get('queue')||'')===k?'active':''}" aria-pressed="${(params.get('queue')||'')===k}">${icon(i)}<span>${t}</span></button>`).join('')}</div><div class="sidebar-bottom"><span class="eyebrow">ПОТОЧНА ВИБІРКА</span><div>${icon('building')}<span>Об’єкти</span><b>${d.total}</b></div><div>${icon('pin')}<span>Без координат</span><b>${d.missing}</b></div></div></aside><div class="workspace-main"><div class="toolbar topbar"><div style="flex:1"><h1>Об’єкти</h1>${!me.demo?'<button id="registry" class="primary">Пошук у ЄДЕССБ</button>':''}<p class="muted">Історична база будівництва та робочі перевірки</p></div>${me.role==='admin'?'<button id="admin">Адміністрування</button>':''}<a id="export" href="/api/export?${E(params.toString())}">Експорт CSV</a></div>${me.demo?'<div class="notice">ДЕМОРЕЖИМ · усі об’єкти та адреси умовні</div>':''}<form id="search" class="toolbar searchbar"><div class="searchfield">${icon('search')}<input name="q" aria-label="Пошук об’єктів" placeholder="Назва, адреса, документ, компанія, ЄДРПОУ" value="${E(params.get('q')||'')}"><kbd>Ctrl K</kbd></div><button class="primary">Знайти</button><button type="button" id="more">${filtersOpen?'Менше фільтрів':'Усі фільтри'}</button><button type="button" id="reset">Скинути</button></form><div class="filters">${sel('region','Регіон',opts.region)}${sel('category','Тип об’єкта',opts.category)}${sel('status','Опрацювання',statuses)}${sel('stage','Стадія',stages)}${sel('added_month','Місяць додавання',d.months||[])}<label>Сортування<select data-filter="sort"><option value="issued">Дата дозволу</option><option value="added">Нові за датою додавання</option><option value="priority">Пріоритетні першими</option><option value="changed">Остання зміна</option><option value="next">Наступна дія</option><option value="name">Назва</option></select></label></div>${filtersOpen?`<div class="panel section"><div class="grid">${sel('locality','Населений пункт',opts.locality,true)}${sel('work_type','Вид робіт',opts.work_type,true)}${sel('consequence','Клас наслідків',[...opts.consequence,'Невідомо'],true)}${sel('source','Джерело',opts.source,true)}${sel('type','Тип документа',opts.type,true)}${sel('state','Стан документа',opts.state,true)}${sel('region','Регіони',opts.region,true)}${sel('category','Типи',opts.category,true)}${sel('exclude_category','Виключити типи',opts.category,true)}${sel('status','Стани опрацювання',statuses,true)}${['issued','start_date','changed','next_action'].map((k,i)=>`<div><small>${['Дозвіл','Фактичний старт','Зміна','Наступна дія'][i]}</small><label>Від<input type="date" data-filter="${k}_from" value="${E(params.get(k+'_from')||'')}"></label><label>До<input type="date" data-filter="${k}_to" value="${E(params.get(k+'_to')||'')}"></label></div>`).join('')}<label><span>Без координат</span><input type="checkbox" data-filter="no_coords" ${params.has('no_coords')?'checked':''}></label><label><span>Без контакту</span><input type="checkbox" data-filter="no_contact" ${params.has('no_contact')?'checked':''}></label><label><span>Невідома дата дозволу</span><input type="checkbox" data-filter="unknown_date" ${params.has('unknown_date')?'checked':''}></label><label><span>Включити архів</span><input type="checkbox" data-filter="archived" ${params.has('archived')?'checked':''}></label></div></div>`:''}<div class="toolbar"><button id="pilot">Пілот · склади та промисловість</button><button id="savefilter">Зберегти фільтр</button><select id="saved"><option value="">Збережені набори</option>${saved.map(s=>`<option value="${E(s.query)}">${E(s.name)}</option>`).join('')}</select></div><p id="regionalstatus" class="notice" role="status" hidden></p><div class="meta">${[...params].filter(([k])=>!['page','map_view'].includes(k)).map(([k,v])=>`<span class="pill">${E(filterNames[k]||k)}${['no_coords','no_contact','unknown_date','archived'].includes(k)?'':': '+E(v)}</span>`).join('')}<strong>${d.total} об’єктів</strong> · ${d.missing} без координат</div><div class="mobile-toggle"><button id="listview" aria-pressed="${view==='list'}">${icon('list')} Список</button><button id="mapview" aria-pressed="${view==='map'}">${icon('map')} Карта</button></div><p id="error" role="alert"></p><div class="split" data-view="${view}"><section class="panel list"><div class="listhead"><h2>Реєстр</h2><span class="pill">${d.total}</span></div>${d.items.length?d.items.map(o=>`<button class="item" data-id="${o.id}"><span class="object-icon">${icon((o.manual_category||o.category)==='Промисловість'?'factory':'building')}</span><div class="item-body"><div class="meta">${badgeStatus(o.status)} ${E(o.manual_category||o.category||'Невідомий тип')}</div><strong>${o.priority?'★ ':''}${E(o.title||'Без назви')}</strong><span class="muted">${E(o.address||'Адреса невідома')}</span><div class="meta"><span>Дозвіл: ${E(o.issued||'невідомо')}</span><span>Стадія: ${E(o.stage)}</span>${o.next_action?`<span>Дія: ${E(o.next_action)}</span>`:''}</div></div><span class="chevron" aria-hidden="true">›</span></button>`).join(''):'<div class="empty">Немає об’єктів за вибраними фільтрами. Скиньте частину фільтрів або імпортуйте дані.</div>'}<div class="pager"><button id="prev" ${d.page<=1?'disabled':''}>Назад</button><small>Сторінка ${d.page}</small><button id="next" ${d.page*30>=d.total?'disabled':''}>Далі</button></div></section><section class="panel map"><div class="maphead"><strong>Карта об’єктів</strong><div class="muted">Оглядова офлайн-карта · без дорожньої деталізації</div></div><div id="mapcanvas"></div><div class="section"><div class="meta">${statuses.map((s,i)=>`<span style="color:${colors[i]}">● ${s}</span>`).join('')}</div><small>У всій вибірці без координат: ${d.missing}</small></div></section></div></div></div>`;
 document.querySelectorAll('[data-filter]').forEach(x=>x.addEventListener('change',()=>set(x.dataset.filter,x.type==='checkbox'?(x.checked?'1':''):x.multiple?[...x.selectedOptions].map(o=>o.value):x.value)));let sort=document.querySelector('[data-filter=sort]');sort.value=params.get('sort')||'issued';document.querySelectorAll('[data-queue]').forEach(x=>x.addEventListener('click',()=>set('queue',x.dataset.queue)));document.querySelectorAll('[data-id]').forEach(x=>x.addEventListener('click',()=>openObject(x.dataset.id)));form('search',b=>set('q',b.q));bind('more',()=>{filtersOpen=!filtersOpen;refresh()});bind('registry',registryScreen);bind('reset',()=>{params=new URLSearchParams();mapBounds=readMapBounds();refresh()});bind('pilot',()=>{params=new URLSearchParams();for(let x of ['Львівська','Вінницька','Київська'])params.append('region',x);for(let x of ['Склад/логістика','Промисловість'])params.append('category',x);refresh()});bind('savefilter',async()=>{let name=prompt('Назва набору');if(name){await api('filters',{name,query:params.toString()});refresh()}});el('saved').onchange=e=>{if(e.target.value){params=new URLSearchParams(e.target.value);mapBounds=readMapBounds(params.get('map_view'));refresh()}};bind('prev',()=>{params.set('page',d.page-1);refresh()});bind('next',()=>{params.set('page',d.page+1);refresh()});bind('listview',()=>{view='list';document.querySelector('.split').dataset.view=view;el('listview').setAttribute('aria-pressed','true');el('mapview').setAttribute('aria-pressed','false')});bind('mapview',()=>{view='map';document.querySelector('.split').dataset.view=view;el('listview').setAttribute('aria-pressed','false');el('mapview').setAttribute('aria-pressed','true')});bind('admin',admin);drawMap();loadMap();updateRegionalContacts(el('regionalstatus'), params.getAll('region'))}
let regionalTimer;
async function updateRegionalContacts(node,regions){
 clearTimeout(regionalTimer);
 regions=regions.filter(r=>opts.registryRegions.includes(r));
 if(me.demo||!node||!regions.length)return;
 node.hidden=false;
 node.textContent='Підготовка перевірки контактів…';
 const q=new URLSearchParams(regions.map(r=>['region',r]));
 async function show(initial){
  try{
   const d=initial?await api('regional-contacts',{regions}):await api('regional-contacts?'+q);
   if(!node.isConnected)return;
   const waiting=d.queued+d.running;
   const processed=d.done+d.no_card+d.no_phone+d.failed;
   node.textContent='Публічні телефони · '+regions.join(', ')+' · '+d.phones+' · перевірено документів: '+processed+' · у черзі: '+waiting+(d.error&&waiting?' · '+d.error:'');
   if(waiting)regionalTimer=setTimeout(()=>show(false),10000);
  }catch(e){if(node.isConnected)node.textContent='Перевірка контактів: '+e.message}
 }
 await show(true);
}
let registryTimer;
function registrySummary(run) {
 const s=run.stats||{};
 if(run.state==='queued')return 'Запит у черзі.';
 if(run.state==='failed')return run.error||'Пошук не завершено.';
 if(run.state==='running')return s.phase||('Переглянуто '+(s.scanned||0)+' · знайдено '+(s.matched||0));
 if(run.state==='done'){
  const counts=s.cached?'Поточний архів уже оброблено.':('Знайдено '+s.matched+' · нових '+s.objects+' · нових версій '+s.versions+' · без змін '+s.unchanged);
  const period=s.archive_period;
  return counts+' '+(period?'Період у назві архіву: '+period.from+' — '+period.to+'.':'Період архіву не зафіксовано.');
 }
 return 'Виберіть одну чи кілька областей. Якщо не вибрати жодної, пошук охопить всю Україну.';
}
async function registryScreen(){
 const selected=params.getAll('region');
 root.innerHTML=`<div class="card">
 <button id="registryback">← До об’єктів</button><h1>Оновлення ЄДЕССБ</h1>
 <section class="panel section"><h2>Живий реєстр</h2>
 <p>Області перевіряються по черзі від свіжих дат до старих. Якщо вибір порожній, перевіряється вся Україна.</p>
 <form id="sweepform"><div class="chips">${opts.registryRegions.map(r=>`<label><input type="checkbox" name="region" value="${E(r)}" ${selected.includes(r)?'checked':''}>${E(r)}</label>`).join(' ')}</div>
 <details><summary>Період і повна перевірка</summary><div class="toolbar">
 <label>Від (необов’язково)<input type="date" name="first" max="${E(me.today)}"></label>
 <label>До (необов’язково)<input type="date" name="last" max="${E(me.today)}"></label>
 <label>Не зупинятися після збігів<input type="checkbox" name="exhaustive"></label>
 </div></details><div class="toolbar"><button class="primary" id="sweeprun" type="submit">Оновити з живого реєстру</button>
 <button type="button" id="sweepresume" hidden>Продовжити з місця зупинки</button>
 <button type="button" id="freshobjects">Відкрити знайдені об’єкти</button></div></form>
 <p id="sweepstatus" role="status">Перевіряю стан…</p><div id="sweepareas"></div></section>
 <details class="panel section" id="sweepissues"><summary>Помилки та ручна звірка</summary>
 <p>Після тимчасової помилки повторюємо через 5, 10 і 15 секунд. Якщо картка не відкрилась, повертаємося до неї після восьми відомих записів поспіль або наприкінці області. Якщо й тоді не вдасться, звірте документ вручну.</p>
 <div class="toolbar"><button type="button" id="issueRefresh">Оновити список</button> <a href="/api/sweep-issues.csv" download>Завантажити CSV</a></div>
 <p id="issueStatus" role="status"></p><div id="issueList"></div></details>
 <section class="panel section"><h2>Звіти</h2><label>Місяць звіту<select id="nationalmonth"><option value="">Усі місяці</option></select></label><div id="nationalreports"></div></section>
 <details class="panel section"><summary>Історичний архів та додаткові об’єкти</summary>
 <p>Архів доповнює старі періоди, але не замінює оновлення живого реєстру.</p>
 <div class="toolbar"><button id="nationalrun">Імпортувати історичний архів</button><button id="freshchernihiv">Оновити додаткові об’єкти</button></div>
 <p id="nationalstatus" role="status"></p><p id="extraStatus" role="status"></p></details></div>`;
 const f=el('sweepform'), statusBox=el('sweepstatus'), month=el('nationalmonth');
 let timer, active=null, reports=[], localError='', pollGeneration=0;
 function leave(query){
  pollGeneration++;clearTimeout(timer);
  if(query!==undefined)params=new URLSearchParams(query);
  return refresh();
 }
 bind('registryback',()=>leave());
 bindSweepIssues();
 bind('freshobjects',()=>{const q=new URLSearchParams('feed=portal&sort=added');for(const r of active?.regions||[])if(active.regions.length<opts.registryRegions.length)q.append('region',r);return leave(q)});
 function renderReports(){
  const previous=month.value;
  month.innerHTML='<option value="">Усі місяці</option>'+[...new Set(reports.map(r=>r.month))].map(m=>'<option>'+E(m)+'</option>').join('');
  if([...month.options].some(o=>o.value===previous))month.value=previous;
  el('nationalreports').innerHTML=reports.filter(r=>!month.value||r.month===month.value).map(r=>`<p><a href="/api/national-report/${r.run_id}">${E(r.filename)}</a> · ${r.kind==='live'?'Живий реєстр':'Архів'} · ${r.count} нових до звітів</p>`).join('')||'<p class="muted">Звітів немає.</p>';
 }
 month.onchange=renderReports;
 async function update(endpoint,body){
  if(!f.isConnected)return;
  const epoch=++pollGeneration;
  clearTimeout(timer);
  try{
   if(endpoint){await api(endpoint,body);localError=''}
   const [live,archive,extra]=await Promise.all([api('live-sweep'),api('national'),api('fresh')]);
   if(!f.isConnected||epoch!==pollGeneration)return;
   active=live.job;
   const states={queued:'у черзі',running:'перевіряється',report:'зберігається звіт',paused:'призупинено',done:'завершено'};
   const labels={queued:'очікує',running:'відкрита сторінка',tail:'повторна звірка відкладених',overlap:'8 відомих поспіль',exhausted:'сторінки закінчилися'};
   const current=active?.areas.find(a=>['running','tail'].includes(a.state))||active?.areas.find(a=>a.state==='queued');
   const complete=active?.areas.filter(a=>['overlap','exhausted'].includes(a.state)).length||0;
   const added=active?.areas.reduce((n,a)=>n+a.new,0)||0;
   const remain=live.due?Math.max(0,Math.ceil((Date.parse(live.due)-Date.now())/86400000)):null;
   statusBox.textContent=(localError?localError+' · ':'')+(active?`Живий реєстр: ${states[active.state]||active.state} · ${complete}/${active.areas.length} областей · ${added} нових`:'Живого оновлення ще немає.')+
    (current?` · ${current.region} · ${current.day} · стор. ${current.page}`:'')+
    (active?.error?' · '+active.error:live.portal_hold?.label?' · '+live.portal_hold.label:'')+(remain===null?'':` · до планового запуску ${remain} дн.`);
   el('sweepareas').innerHTML=active&&active.areas.length?`<details><summary>Результати по областях</summary>${active.areas.map(a=>`<p>${E(a.region)} · ${E(labels[a.state]||a.state)} · ${a.new} нових · ${a.known} відомих${a.unresolved?' · '+a.unresolved+' не звірено':''}</p>`).join('')}</details>`:'';
   el('sweeprun').disabled=!!active&&['queued','running','report','paused'].includes(active.state);
   el('sweepresume').hidden=active?.state!=='paused';
   el('sweepresume').disabled=live.portal_hold?.kind==='rate_limit';
   reports=archive.reports||[];
   renderReports();
   el('nationalrun').disabled=!!archive.job&&['queued','running'].includes(archive.job.state);
   el('nationalstatus').textContent=archive.job?registrySummary(archive.job):'';
   el('freshchernihiv').disabled=['queued','running'].includes(extra.chernihiv?.state);
   el('extraStatus').textContent=extra.chernihiv?.id?'Додаткові об’єкти: '+(extra.chernihiv.error||extra.chernihiv.discovered+' додано'):'';
  }catch(e){if(f.isConnected&&epoch===pollGeneration){localError=e.message;statusBox.textContent=e.message}}
  if(f.isConnected&&epoch===pollGeneration)timer=setTimeout(()=>update(),6500);
 }
 f.onsubmit=e=>{e.preventDefault();const form=new FormData(f);update('live-sweep',{regions:form.getAll('region'),first:form.get('first'),last:form.get('last'),exhaustive:form.has('exhaustive')})};
 bind('sweepresume',()=>update('live-sweep',{resume:true}));
 bind('nationalrun',()=>update('national',{}));
 bind('freshchernihiv',()=>update('fresh',{provider:'chernihiv'}));
 update();
}
function bindSweepIssues(){
 const panel=el('sweepissues'), box=el('issueList'), status=el('issueStatus'), refreshBtn=el('issueRefresh');
 let busy=false, cursor=null, loaded=false;
 const states={queued:'У черзі',running:'Перевіряється',retrying:'Очікує автоматичного повтору',manual_queued:'Ручний повтор у черзі',blocked:'Зупинено джерелом',retry:'Очікує повтору',retry_wait:'Очікує повтору',
  deferred:'Відкладено до завершальної перевірки',unresolved:'Потребує ручної звірки',manual:'Потребує ручної звірки',
  exhausted:'Потребує ручної звірки',resolved:'Звірено',assigned:'Прив’язано',done:'Звірено',failed:'Потребує ручної звірки'};
 const kinds={timeout:'Тайм-аут',connection:'З’єднання',server:'Тимчасова помилка реєстру',access_denied:'Доступ обмежено',format:'Формат картки',missing_region:'Не визначено область',region_mismatch:'Область не збігається',not_applicable:'Поза межами оновлення',network:'Помилка мережі',http:'Помилка реєстру',http_error:'Помилка реєстру',
  rate_limit:'Реєстр обмежив запити',not_found:'Картку не знайдено',parse:'Не вдалося прочитати картку',
  mismatch:'Дані картки не збігаються',identity:'Не підтверджено об’єкт',temporary:'Тимчасова помилка',unknown:'Інша помилка'};
 function original(raw){
  try{const u=new URL(raw);return u.protocol==='https:'&&u.host==='e-construction.gov.ua'&&!u.username&&!u.password?u.href:null}catch{return null}
 }
 function row(issue){
  const actionable=['unresolved','manual','exhausted','failed'].includes(issue.state);
  const retry=issue.can_retry??actionable, assign=issue.can_assign??actionable;
  const source=original(issue.url);
  const regionOpts=opts.registryRegions.map(r=>`<option value="${E(r)}" ${r===issue.region?'selected':''}>${E(r)}</option>`).join('');
  const retryAt=Date.parse(issue.due);
  const due=Number.isFinite(retryAt)&&['queued','retrying','manual_queued'].includes(issue.state)
   ?' · Орієнтовно: '+new Date(retryAt).toLocaleString('uk-UA'):'';
  const errors=[kinds[issue.error_kind]||'Помилка перевірки',issue.error].filter((v,i,a)=>v&&a.indexOf(v)===i).join(' · ');
  return `<article class="note"><strong>${E(issue.number||'Без номера документа')}</strong>
   <div>${E(issue.region||'Область не підтверджено')} · ${E(issue.day||'Без дати')}</div>
   <div>${E(states[issue.state]||'Потребує уточнення')} · Спроб: ${E(issue.attempts??0)}${E(due)}</div>
   <div>${E(errors)}</div>
   <div class="toolbar">${source?`<a href="${E(source)}" target="_blank" rel="noopener noreferrer">Відкрити картку ЄДЕССБ</a>`:''}
   ${issue.object_id?`<button type="button" data-issue-open="${E(issue.object_id)}">Відкрити об’єкт</button>`:''}
   ${retry?`<button type="button" data-issue-retry="${E(issue.id)}">Повторити один раз</button>`:''}</div>
   ${assign?`<details><summary>Звірити і прив’язати вручну</summary>
   <p>Вкажіть ID наявного об’єкта або підтверджені назву й адресу з документа. Новий об’єкт збереже ці дані без вигаданої точки на карті.</p>
   <form data-issue-assign="${E(issue.id)}"><div class="grid">
   <label>Область<select name="region" required><option value="">Виберіть область</option>${regionOpts}</select></label>
   <label>ID наявного об’єкта<input name="object_id" type="number" min="1" step="1"></label>
   <label>Назва нового об’єкта<input name="title" maxlength="400" value="${E(issue.title||'')}"></label>
   <label>Підтверджена адреса<input name="address" maxlength="500" value="${E(issue.address||'')}"></label></div>
   <label><input type="checkbox" required>Підтверджую, що перевірив документ і зіставив об’єкт</label>
   <button type="submit">Підтвердити прив’язку</button></form></details>`:''}</article>`;
 }
 async function load(after=null,body=null){
  if(busy||!panel.isConnected)return;
  busy=true;refreshBtn.disabled=true;
  status.textContent=body?'Зберігаю рішення…':'Завантажую список…';
  try{
   if(body)await api('sweep-issues',body);
   const data=await api('sweep-issues'+(after==null?'':'?after='+encodeURIComponent(after)));
   if(!panel.isConnected)return;
   const rows=data.items||[];
   cursor=data.next??null;loaded=true;
   const markup=rows.length?rows.map(row).join(''):'<p class="muted">У цій черзі немає записів.</p>';
   box.querySelector('#issueMore')?.remove();
   if(after==null)box.innerHTML=markup;else box.insertAdjacentHTML('beforeend',markup);
   if(cursor!==null)box.insertAdjacentHTML('beforeend','<button type="button" id="issueMore">Показати ще</button>');
   status.textContent=body?(body.action==='retry'?'Одну повторну спробу поставлено у чергу.':'Прив’язку збережено.'):'';
  }catch(e){if(panel.isConnected)status.textContent=e.message}
  finally{busy=false;refreshBtn.disabled=false}
 }
 panel.addEventListener('toggle',()=>{if(panel.open&&!loaded)load()});
 refreshBtn.onclick=()=>load();
 box.addEventListener('click',e=>{
  const b=e.target.closest('button');if(!b)return;
  if(b.id==='issueMore')return load(cursor);
  if(b.dataset.issueOpen)return openObject(b.dataset.issueOpen).catch(showError);
  if(b.dataset.issueRetry)return load(null,{id:Number(b.dataset.issueRetry),action:'retry'});
 });
 box.addEventListener('submit',e=>{
  const form=e.target;if(!form.matches('[data-issue-assign]'))return;e.preventDefault();
  const f=new FormData(form),id=Number(form.dataset.issueAssign),region=f.get('region');
  const object_id=Number(f.get('object_id')),title=f.get('title').trim(),address=f.get('address').trim();
  if(!region||(!object_id&&(!title||!address))){status.textContent='Виберіть область і вкажіть ID наявного об’єкта або назву та підтверджену адресу.';return}
  load(null,{id,action:'assign',region,...(object_id?{object_id}:{title,address})});
 });
}
function readMapBounds(raw){
 const b=Array.isArray(raw)?raw:(typeof raw==='string'?raw.split(',').map(Number):[]);
 if(b.length!==4||b.some(x=>!Number.isFinite(x)))return [44,22,53,41];
 const [s,w,n,e]=b;
 return s>=-90&&n<=90&&w>=-180&&e<=180&&n-s>=0.000001&&e-w>=0.000001?b:[44,22,53,41];
}
let mapRequest=0,mapAbort=null;
function mapURL(bounds,extra={}){
 const q=new URLSearchParams(params);q.delete('map_view');q.delete('page');
 q.set('viewport',bounds.join(','));
 for(const [k,v] of Object.entries(extra))q.set(k,v);
 return '/api/map?'+q.toString();
}
async function readMap(url,signal){
 const r=await fetch(url,{signal});const data=await r.json();
 if(!r.ok)throw Error(data.error||'Не вдалося завантажити карту');
 return data;
}
async function loadMap(){
 const marker=el('viewportMarkers'),txt=el('viewportStatus');
 if(!marker||!txt)return;
 mapAbort?.abort();mapAbort=new AbortController();
 const request=++mapRequest,bounds=[...mapBounds];
 txt.textContent='Завантажуємо об’єкти…';
 try{
  const data=await readMap(mapURL(bounds),mapAbort.signal);
  if(request!==mapRequest||!marker.isConnected)return;
  txt.textContent=data.mapped?'Об’єктів у видимій ділянці: '+data.mapped.toLocaleString('uk-UA'):'У видимій ділянці немає об’єктів за цими фільтрами.';
  const [s,w,n,e]=bounds;
  marker.innerHTML=data.groups.map((g,i)=>{
   const x=40+(g.lon-w)/(e-w)*520,y=360-(g.lat-s)/(n-s)*320;
   const label=g.size>1?g.size+' об’єктів':g.title||'Об’єкт без назви';
   const color=g.priority?'#b98930':g.size>1?'#496b97':colors[statuses.indexOf(g.status)]||'#777';
   const value=g.size>1?(g.size>999?'999+':g.size):(g.priority?'★':'');
   return `<g class="point" data-group="${i}" tabindex="0" role="button" aria-label="${E(label)}"><circle cx="${x}" cy="${y}" r="${g.size>1?12:7}" fill="${color}" stroke="white" stroke-width="2"/><text x="${x}" y="${y+3}" fill="white" font-size="8" text-anchor="middle">${value}</text><title>${E(label)}</title></g>`;
  }).join('');
  marker.querySelectorAll('[data-group]').forEach(node=>{
   const g=data.groups[Number(node.dataset.group)];
   const choose=()=>g.size===1?openObject(g.id):openCluster(g,bounds);
   node.onclick=choose;node.onkeydown=ev=>{if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();choose()}};
  });
 }catch(e){if(e.name!=='AbortError'&&marker.isConnected&&request===mapRequest){txt.textContent=e.message;const retry=document.createElement('button');retry.textContent='Повторити';retry.onclick=loadMap;txt.append(' ',retry)}}
}
function moveMap(b){
 mapBounds=readMapBounds(b);
 params.set('map_view',mapBounds.join(','));
 history.replaceState(null,'','#'+params.toString());
 drawMap();loadMap();
}
function zoomMap(f,center=null){
 const [s,w,n,e]=mapBounds;
 const dy=Math.max(.0005,Math.min(14,(n-s)*f/2)),dx=Math.max(.00075,Math.min(25,(e-w)*f/2));
 const cy=Math.min(90-dy,Math.max(-90+dy,center?.[0]??(s+n)/2));
 const cx=Math.min(180-dx,Math.max(-180+dx,center?.[1]??(w+e)/2));
 moveMap([cy-dy,cx-dx,cy+dy,cx+dx]);
}
function openCluster(g,bounds){
 const host=el('cluster');
 host.innerHTML=`<div class="toolbar"><strong>${g.size} об’єктів у групі</strong><button type="button" id="zoomCluster">Наблизити групу</button><button type="button" id="closeCluster">Закрити</button></div><div id="clusterRows" class="list"></div><p id="clusterState" role="status"></p><button type="button" id="clusterMore" hidden>Ще об’єкти</button>`;
 const rows=el('clusterRows'),state=el('clusterState'),more=el('clusterMore');
 let cursor=0;
 async function page(){
  more.disabled=true;state.textContent='Завантажуємо список…';
  try{
   const d=await readMap(mapURL(bounds,{cell:g.gx+','+g.gy,after:cursor}));
   if(!rows.isConnected)return;
   const frag=document.createDocumentFragment();
   for(const x of d.items){
    const b=document.createElement('button');b.type='button';b.className='item';
    b.textContent=x.title||'Об’єкт без назви';b.onclick=()=>openObject(x.id);frag.append(b);
   }
   rows.append(frag);
   state.textContent='Показано '+rows.children.length+' із '+g.size;
   if(d.next!==null)cursor=d.next;
   more.hidden=d.next===null;
  }catch(e){if(rows.isConnected){state.textContent=e.message;more.hidden=false;}}
  finally{more.disabled=false;}
 }
 more.onclick=page;
 bind('zoomCluster',()=>zoomMap(.28,[g.lat,g.lon]));
 bind('closeCluster',()=>{host.replaceChildren()});
 page();
}
function drawMap(){
 const m=el('mapcanvas');if(!m)return;
 const bounds=mapBounds,[south,west,north,east]=bounds;
 const X=x=>40+(x-west)/(east-west)*520,Y=y=>360-(y-south)/(north-south)*320;
 m.innerHTML=`<svg viewBox="0 0 600 400" role="img" aria-label="Координатна схема України"><defs><clipPath id="mapclip"><rect x="40" y="40" width="520" height="320"/></clipPath></defs><rect x="40" y="40" width="520" height="320" fill="#1d232e" stroke="#3f4551"/><g clip-path="url(#mapclip)"><path fill="#323b43" stroke="#69747e" stroke-width="1" fill-rule="evenodd" d="${land.map(r=>r.map(([lon,lat],i)=>(i?'L':'M')+X(lon).toFixed(1)+' '+Y(lat).toFixed(1)).join(' ')+' Z').join(' ')}"/>${[['Львів',49.84,24.03],['Вінниця',49.23,28.47],['Київ',50.45,30.52],['Одеса',46.48,30.73],['Дніпро',48.46,35.05],['Харків',49.99,36.23]].map(([n,lat,lon])=>`<text x="${X(lon)+9}" y="${Y(lat)-7}" font-size="11" fill="#ccd1dc">${n}</text>`).join('')}</g>${Array.from({length:7},(_,i)=>`<path d="M40 ${40+i*53.3}H560" stroke="#434b58"/><text x="4" y="${44+i*53.3}" font-size="11" fill="#aeb6c7">${(north-i*(north-south)/6).toFixed(1)}°</text>`).join('')}${Array.from({length:8},(_,i)=>`<path d="M${40+i*74.28} 40V360" stroke="#434b58"/><text x="${28+i*74.28}" y="380" font-size="11" fill="#aeb6c7">${(west+i*(east-west)/7).toFixed(1)}°</text>`).join('')}<g id="viewportMarkers"></g></svg><div class="section"><div class="toolbar"><button id="zoomIn" aria-label="Збільшити масштаб">＋</button><button id="zoomOut" aria-label="Зменшити масштаб">−</button><small>Перетягніть, щоб змістити карту.</small></div><p id="viewportStatus" role="status"></p><label>Межі: південь, захід, північ, схід<input id="bbox" value="${E(bounds.join(','))}"></label><div class="toolbar"><button id="area">Фільтрувати список цією ділянкою</button><button id="areaReset">Уся Україна</button></div><div id="cluster"></div></div>`;
 // The map draws the same marker for every source; source remains on record details.
 m.querySelector('svg').setAttribute('role','group');
 const missingOnly=params.has('no_coords');
 el('viewportStatus').insertAdjacentHTML('afterend',
  '<div class="toolbar"><small>Без координат об’єкт залишається у списку. Точку за центром населеного пункту не підставляємо.</small><button id="mapMissing" type="button" aria-pressed="'+missingOnly+'">'+(missingOnly?'Показати всі об’єкти':'Показати об’єкти без координат')+'</button></div>');
 bind('mapMissing',()=>{
  params.delete('bbox'); // A null coordinate cannot be inside a filtered viewport.
  view='list';
  return set('no_coords',missingOnly?'':'1');
 });
 bind('zoomIn',()=>zoomMap(.6));bind('zoomOut',()=>zoomMap(1.5));
 const svg=m.querySelector('svg');
 let drag=null;
 svg.addEventListener('pointerdown',ev=>{
  if(ev.target.closest('[data-group]'))return;
  drag={x:ev.clientX,y:ev.clientY,b:svg.getBoundingClientRect()};
  svg.setPointerCapture(ev.pointerId);
 });
 svg.addEventListener('pointercancel',()=>{drag=null});
 svg.addEventListener('pointerup',ev=>{
  if(!drag)return;
  const [s,w,n,e]=bounds,scale=Math.min(drag.b.width/600,drag.b.height/400);
  const dx=(ev.clientX-drag.x)*(e-w)/(scale*520),dy=(ev.clientY-drag.y)*(n-s)/(scale*320);
  drag=null;
  if(Math.abs(dx)+Math.abs(dy)>.000001){
   const ns=Math.min(90-(n-s),Math.max(-90,s+dy));
   const nw=Math.min(180-(e-w),Math.max(-180,w-dx));
   moveMap([ns,nw,ns+n-s,nw+e-w]);
  }
 });
 bind('area',()=>{
  const b=el('bbox').value.split(',').map(Number);
  if(readMapBounds(b)!==b)throw Error('Невірні межі карти');
  mapBounds=b;params.set('map_view',b.join(','));set('bbox',b.join(','));
 });
 bind('areaReset',()=>{mapBounds=[44,22,53,41];params.delete('map_view');set('bbox','')});
}
function renderPicker(o){let host=el('pickmap');if(!host)return;let lat=o.manual_lat??o.lat,lon=o.manual_lon??o.lon,b=lat!=null?[lat-.08,lon-.13,lat+.08,lon+.13]:[44,22,53,41];function render(){let [s,w,n,e]=b,X=x=>10+(x-w)/(e-w)*580,Y=y=>250-(y-s)/(n-s)*240;host.innerHTML=`<small>Виберіть приблизну точку на карті або введіть точні координати.</small><svg viewBox="0 0 600 260" style="width:100%;max-height:260px;cursor:crosshair;background:#1d232e" role="img" aria-label="Вибір координат"><defs><clipPath id="pickclip"><rect x="10" y="10" width="580" height="240"/></clipPath></defs><g clip-path="url(#pickclip)"><path fill="#323b43" stroke="#69747e" fill-rule="evenodd" d="${land.map(r=>r.map(([x,y],i)=>(i?'L':'M')+X(x).toFixed(1)+' '+Y(y).toFixed(1)).join(' ')+' Z').join(' ')}"/>${lat!=null?`<circle cx="${X(lon)}" cy="${Y(lat)}" r="6" fill="#e84c60" stroke="white" stroke-width="2"/>`:''}</g></svg><button type="button" id="pickzoom">Наблизити вибрану точку</button>`;host.querySelector('svg').onclick=ev=>{let svg=host.querySelector('svg'),p=svg.createSVGPoint();p.x=ev.clientX;p.y=ev.clientY;let q=p.matrixTransform(svg.getScreenCTM().inverse());if(q.x<10||q.x>590||q.y<10||q.y>250)return;lat=n-(q.y-10)*(n-s)/240;lon=w+(q.x-10)*(e-w)/580;el('pointform').elements.lat.value=lat.toFixed(6);el('pointform').elements.lon.value=lon.toFixed(6);render()};bind('pickzoom',()=>{if(lat==null)return;let dy=(n-s)*.2,dx=(e-w)*.2;b=[lat-dy,lon-dx,lat+dy,lon+dx];render()})}render()}
async function openObject(id){try{scroll=window.scrollY;detail=await api('object/'+id);tab='Огляд';renderDetail();window.scrollTo(0,0)}catch(e){showError(e)}}async function change(action,b={}){detail=await api('object/'+detail.id,{revision:detail.revision,action,...b});renderDetail()}
function permitTools(d){return d.source==='edessb'?'<div><button data-permit="'+Number(d.id)+'">Уточнити з картки ЄДЕССБ</button><div id="permit-'+Number(d.id)+'" role="status"></div></div>':''}
function cardSummary(c){
 const org=(c.companies||[]).map(x=>'<div><b>'+E(x.name)+'</b> · '+E(x.role)+' · ЄДРПОУ '+E(x.code)+(x.phones?.length?' · тел. '+E(x.phones.join(', ')):'')+(x.emails?.length?' · '+E(x.emails.join(', ')):'')+'</div>').join('');
 const staff=(c.people||[]).map(x=>'<div>'+E(x.name)+' · '+E(x.role)+'</div>').join('');
 const url=safeURL(c.url||c.search);
 return (org||staff||'<div>У публічній картці немає підтверджених контактів.</div>')+staff+(url?'<a href="'+E(url)+'" target="_blank" rel="noopener noreferrer">Офіційна картка</a>':'');
}
function bindPermits(o){
 for(const b of document.querySelectorAll('[data-permit]')){
  const id=b.dataset.permit,node=el('permit-'+id);
  api('permit-card/'+id).then(c=>{if(c.checked&&node.isConnected&&!b.disabled)node.innerHTML=cardSummary(c)}).catch(()=>{});
  b.onclick=async()=>{b.disabled=true;node.textContent='Перевіряємо публічну картку…';try{
   node.innerHTML=cardSummary(await api('permit-card/'+id,{}));
  }catch(e){node.textContent=e.message}finally{b.disabled=false}};
 }
}
function renderDetail(){let o=detail;root.innerHTML=`<div class="card"><button id="back">← До об’єктів</button><div class="toolbar"><div style="flex:1"><div class="meta">${badgeStatus(o.status)} ${E(o.manual_category||o.category||'Невідомий тип')}</div><h1>${E(o.title||'Без назви')}</h1><p class="muted">${E(o.address||'Немає адреси')}</p></div>${o.status!=='В роботі'?'<button class="primary" id="take">Взяти в роботу</button>':''}<button id="priority" aria-pressed="${!!o.priority}">${o.priority?'★ Пріоритетний':'☆ У пріоритет'}</button><button id="comment">Додати коментар</button></div><div class="panel section grid">${kv('Фактична стадія',o.stage)}${(!o.stage_date||Date.parse(me.today)-Date.parse(o.stage_date)>30*86400000)?'<div class="notice">Потребує перевірки стадії</div>':''}${kv('Відповідальний',o.owner_name)}${kv('Джерело перевірено',o.checked?.slice(0,10))}${kv('Наступна дія',o.next_action)}${kv('Хто будує',o.companies.map(c=>c.name+' · '+c.role).join('; '))}${kv('Остання примітка',o.notes[0]?.text)}</div><div class="tabs">${['Огляд','Документи й зміни','Компанії й контакти','Опрацювання'].map(t=>`<button data-tab="${t}" class="${tab===t?'active':''}">${t}</button>`).join('')}</div><p id="error" role="alert"></p><div class="panel section" id="tabbody"></div></div>`;bind('back',navigateList);bind('take',()=>change('take'));bind('priority',()=>change('priority',{priority:!o.priority}));bind('comment',()=>{tab='Опрацювання';renderDetail();el('noteform').querySelector('textarea').focus()});document.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>{tab=b.dataset.tab;renderDetail()});let t=el('tabbody');if(tab==='Огляд'){t.innerHTML=`<div class="grid">${kv('Регіон',o.region)}${kv('Вид робіт',o.work_type)}${kv('Клас наслідків',o.consequence)}${kv('Додано в базу',o.created?.slice(0,10))}${kv('Остання зміна',o.changed?.slice(0,10))}${kv('Фактичний старт',o.start_date)}${kv('Спостереження',o.stage_date)}${kv('Підтвердження стадії',o.stage_note)}${kv('Офіційна категорія',o.category)}${kv('Ручна категорія',o.manual_category)}${kv('Координати джерела',o.lat!=null?`${o.lat}, ${o.lon}`:null)}${kv('Ручна точка',o.manual_lat!=null?`${o.manual_lat}, ${o.manual_lon}`:null)}</div><h2>Уточнити тип об’єкта</h2><form id="categoryform"><label>Тип<select name="category">${options(opts.category,o.manual_category||o.category)}</select></label><label>Причина<input name="reason" required></label><button>Зберегти уточнення</button></form><h2>Уточнити фактичну стадію</h2><form id="stageform"><label>Стадія<select name="stage">${options(stages,o.stage)}</select></label><label>Дата спостереження<input type="date" name="date" value="${E(me.today)}" required></label><label>Дата старту (якщо відома)<input type="date" name="start_date" value="${E(o.start_date||'')}"></label><label>Джерело або нотатка<textarea name="note" required></textarea></label><button>Зберегти стадію</button></form><h2>Уточнити координати</h2><form id="pointform"><div class="grid"><label>Широта<input name="lat" type="number" step="any" required value="${E(o.manual_lat??o.lat??'')}"></label><label>Довгота<input name="lon" type="number" step="any" required value="${E(o.manual_lon??o.lon??'')}"></label></div><div id="pickmap"></div><label>Причина<input name="reason" required></label><button>Підтвердити точку</button></form>`;form('categoryform',b=>change('category',b));form('stageform',b=>change('stage',b));form('pointform',b=>change('point',b));renderPicker(o)}else if(tab==='Документи й зміни'){t.innerHTML=`<h2>Документи (${o.documents.length})</h2>${o.documents.map(d=>`<div class="note"><b>${E(d.number||d.official_id)}</b> · ${E(d.type)}<div>${E(d.state)} · ${E(d.issued||'Дата невідома')}</div>${safeURL(d.url)?`<a href="${E(safeURL(d.url))}" target="_blank" rel="noopener noreferrer">Джерело</a>`:''}${permitTools(d)}</div>`).join('')}<h2>Версії та факти</h2>${o.versions.map(v=>`<details class="note"><summary>${E(v.number||'Документ')} · ${E(v.modified||'Дата невідома')} · отримано ${E(v.received.slice(0,10))}</summary><pre>${E(JSON.stringify(JSON.parse(v.payload),null,2))}</pre></details>`).join('')}`;bindPermits(o)}else if(tab==='Компанії й контакти'){t.innerHTML=`<h2>Учасники за документами</h2>${o.documents.filter(d=>d.source==='edessb').map(d=>permitTools(d)).join('')}${o.companies.length?o.companies.map(c=>`<div class="note"><strong>${E(c.name)}</strong><div>${E(c.role)} · ЄДРПОУ ${E(c.code||'не підтверджено')}</div><small>${c.code?'Код із документа; юридичну назву окремо не перевірено':'Потребує звірки: кандидат без коду'}</small>${c.id?`<p><button data-contact="${c.id}">Перевірити контакт</button> <small>${E(o.contact_jobs.find(j=>j.company_id===c.id)?.status||'Не запитано')}</small></p>${o.company_checks.filter(a=>a.company_id===c.id).slice(-1).map(a=>`<div>${E(a.legal_name)} · ${E(a.state)} · ${E(a.checked.slice(0,10))} ${safeURL(a.url)?`<a href="${E(safeURL(a.url))}" target="_blank" rel="noopener noreferrer">Джерело</a>`:''}</div>`).join('')}`:''}${o.contacts.filter(a=>a.company_id===c.id).map(a=>`<div>${E(a.kind)}: ${E(a.value)} · ${E(a.state)} · ${E(a.checked)} ${safeURL(a.url)?`<a href="${E(safeURL(a.url))}" target="_blank" rel="noopener noreferrer">Джерело</a>`:''} <button data-copy="${E(a.value)}">Скопіювати</button></div>`).join('')||'<p class="muted">Контакти не знайдено / не перевірено</p>'}</div>`).join(''):'<p class="muted">Немає підтверджених учасників у завантажених документах.</p>'}<p class="notice">Підтверджені публічні телефони додаються під час перевірки області. Якщо телефон не опубліковано, він залишиться невідомим.</p>`;t.querySelectorAll('[data-contact]').forEach(b=>b.onclick=async()=>{try{await change('contact_request',{company_id:Number(b.dataset.contact)})}catch(e){showError(e)}});t.querySelectorAll('[data-copy]').forEach(b=>b.onclick=()=>navigator.clipboard.writeText(b.dataset.copy))}else{t.innerHTML=`<h2>Робочий статус</h2><form id="statusform"><label>Статус<select name="status">${options(statuses,o.status)}</select></label><label>Причина / результат<input name="reason" value="${E(o.reason||'')}"></label><label>Наступна перевірка<input name="next_action" type="date" value="${E(o.next_action||'')}"></label><button class="primary">Зберегти статус</button></form>${me.role!=='manager'?`<h2>Відповідальний</h2><form id="assign"><select name="owner"><option value="">Не призначено</option>${opts.users.map(u=>`<option value="${u.id}" ${u.id===o.owner?'selected':''}>${E(u.name)}</option>`).join('')}</select><button>Перепризначити</button></form>`:''}<h2>Примітки</h2><form id="noteform"><textarea name="text" placeholder="Що дізналися про об’єкт?" required></textarea><button>Додати примітку</button></form>${o.notes.map(n=>`<div class="note"><small>${E(n.author_name)} · ${E(n.created.slice(0,16).replace('T',' '))} UTC</small><div>${E(n.text)}</div>${(me.id===n.author||me.role!=='manager')?`<button data-editnote="${n.id}">Редагувати</button>`:''}${o.note_versions.filter(v=>v.note_id===n.id).map(v=>`<details><summary>Редакція · ${E(v.at.slice(0,16))}</summary>${E(v.old_text)}</details>`).join('')}</div>`).join('')}<h2>Наступні дії</h2><form id="schedule"><label>Дата<input name="due" type="date" required value="${E(o.next_action||me.today)}"></label><button>Запланувати</button></form>${o.actions.map(a=>`<div class="note">${E(a.due)} · ${a.closed?E(a.result):'Відкрита дія'} ${!a.closed?`<button data-close="${a.id}">Закрити</button> <button data-reschedule="${a.id}">Перенести</button>`:''}</div>`).join('')}<h2>Теги</h2><form id="tagsform"><input name="tags" value="${E(o.tags||'')}" placeholder="Теги через кому"><button>Зберегти теги</button></form><h2>Архів</h2><button id="archive">${o.archived?'Повернути з архіву':'Архівувати'}</button>`;form('tagsform',b=>change('tags',b));t.querySelectorAll('[data-editnote]').forEach(b=>b.onclick=async()=>{let n=o.notes.find(x=>x.id===Number(b.dataset.editnote)),text=prompt('Редагувати примітку',n.text);if(text)try{await change('edit_note',{note_id:n.id,text})}catch(e){showError(e)}});t.querySelectorAll('[data-reschedule]').forEach(b=>b.onclick=async()=>{let a=o.actions.find(x=>x.id===Number(b.dataset.reschedule)),due=prompt('Нова дата (РРРР-ММ-ДД)',a.due);if(due)try{await change('reschedule',{action_id:a.id,due})}catch(e){showError(e)}});form('statusform',b=>change('status',b));form('noteform',b=>change('note',b));form('schedule',b=>change('schedule',b));form('assign',b=>change('assign',b));bind('archive',()=>change('archive',{archived:!o.archived}));t.querySelectorAll('[data-close]').forEach(b=>b.onclick=async()=>{let result=prompt('Результат дії');if(result)try{await change('close',{action_id:Number(b.dataset.close),result})}catch(e){showError(e)}})};if(tab==='Компанії й контакти')bindPermits(o)}
async function admin(){let [logs,conflicts,sources,quarantine,jobs,merges]=await Promise.all(['logs','conflicts','sources','quarantine','contact-jobs','merges'].map(k=>api('admin/'+k)));root.innerHTML=`<div class="admin"><button id="back">← До об’єктів</button><h1>Адміністрування</h1><p class="notice">Ручний імпорт потрібен лише для додаткових джерел. Публічний архів ЄДЕССБ завантажується через «Пошук у ЄДЕССБ».</p><p id="error" role="alert"></p><div class="panel section"><h2>Ручний імпорт</h2><form id="upload"><label>Файл JSON, CSV або ZIP<input type="file" name="file" accept=".json,.csv,.zip" required></label><label>Джерело<input name="source" value="edessb" required></label><label>Період<input name="period" placeholder="Рік / дати"></label><label>Зіставлення полів JSON (необов’язково)<textarea name="mapping" placeholder='{"document_id":"official_document_field","object_id":"official_object_field"}'></textarea></label><button>Попередній перегляд</button></form><div id="preview"></div></div><h2>Журнал імпорту</h2><div class="panel scroll"><table><thead><tr><th>Джерело</th><th>Початок</th><th>Стан</th><th>Результат</th></tr></thead><tbody>${logs.map(l=>`<tr><td>${E(l.source)}</td><td>${E(l.started)}</td><td>${E(l.status)}</td><td>${E(l.stats)}</td></tr>`).join('')}</tbody></table></div><h2>Джерела</h2>${sources.map(s=>`<div class="panel section"><b>${E(s.name)}</b> · ${s.enabled?'Увімкнено':'Вимкнено'}<p>Остання спроба: ${E(s.last_attempt)} · успіх: ${E(s.last_success)}</p><small>${E(s.url)}</small></div>`).join('')||'<p>Джерела ще не налаштовані фоновим процесом.</p>'}<h2>Карантин</h2>${quarantine.map(q=>`<div class="note">Імпорт ${q.import_id} · ${E(q.reason)} · <small>${E(q.record_hash.slice(0,12))}</small></div>`).join('')||'<p>Карантин порожній</p>'}<h2>Потрібна перевірка</h2>${conflicts.map(c=>`<div class="panel section"><b>${E(c.reason)}</b><pre>${E(c.payload)}</pre><button data-obj="${c.object_id}">Картка ${c.object_id}</button> <button data-resolve="${c.id}">Залишити окремо / поточний стан</button></div>`).join('')||'<p>Немає конфліктів</p>'}<h2>Підтверджене злиття об’єктів</h2><div class="panel section"><form id="mergeform"><label>ID дубля<input name="source" type="number" min="1" required></label><label>ID картки, що залишиться<input name="target" type="number" min="1" required></label><button>Порівняти картки</button></form><div id="mergepreview"></div></div>${merges.map(m=>`<div class="note">Злиття ${m.id}: ${m.source_id} → ${m.target_id} · ${E(m.at)} ${m.undone?'Скасовано':`<button data-undo="${m.id}">Скасувати злиття</button>`}</div>`).join('')}<h2>Черга контактів</h2><div class="panel section">${jobs.map(j=>`<div class="note">${E(j.name)} · ${E(j.code)} · ${E(j.status)} <button data-check="${j.company_id}">Результат перевірки</button></div>`).join('')||'<p>Немає запитів</p>'}<div id="contactcheck"></div></div><h2>Довідник типів</h2><div class="panel section"><form id="dictionary"><label>Новий тип<input name="value" required></label><button>Додати</button></form></div></div>`;bind('back',navigateList);root.querySelectorAll('[data-obj]').forEach(b=>b.onclick=()=>openObject(b.dataset.obj));root.querySelectorAll('[data-resolve]').forEach(b=>b.onclick=async()=>{let reason=prompt('Причина рішення');if(reason)try{await api('admin/conflict-resolve',{id:Number(b.dataset.resolve),reason});admin()}catch(e){showError(e)}});root.querySelectorAll('[data-undo]').forEach(b=>b.onclick=async()=>{if(confirm('Скасувати злиття?'))try{await api('admin/merge-undo',{merge_id:Number(b.dataset.undo)});admin()}catch(e){showError(e)}});form('mergeform',async b=>{let p=await api('admin/merge-preview',b);el('mergepreview').innerHTML=`<h3>Порівняння</h3><div class="grid"><div><b>Дубль</b><pre>${E(JSON.stringify(p.source,null,2))}</pre></div><div><b>Основна картка</b><pre>${E(JSON.stringify(p.target,null,2))}</pre></div></div><p>Документів: ${p.documents.length} · приміток: ${p.notes.length} · дій: ${p.actions.length} · записів аудиту: ${p.audit_count}</p><form id="mergecommit">${Object.entries(p.manual_conflicts).map(([k,v])=>`<div><b>${E(k)}</b><pre>${E(JSON.stringify(v,null,2))}</pre><select name="${E(k)}" required><option value="">Оберіть значення</option><option value="source">Із дубля</option><option value="target">З основної картки</option></select></div>`).join('')}<button class="primary">Підтвердити злиття</button></form>`;form('mergecommit',async choices=>{await api('admin/merge',{...b,choices,preview_hash:p.preview_hash});admin()})});root.querySelectorAll('[data-check]').forEach(b=>b.onclick=()=>{el('contactcheck').innerHTML=`<form id="checkform"><h3>Публічний робочий контакт (ручна перевірка)</h3><label>Юридична назва<input name="legal_name"></label><label>URL джерела<input name="url" type="url"></label><label>Стан<select name="state">${options(['Потребує звірки','Підтверджено','Не знайдено'],'Потребує звірки')}</select></label><label>Сайт<input name="website" type="url"></label><label>Телефон компанії<input name="phone"></label><label>Email компанії<input name="email" type="email"></label><button>Зберегти результат</button></form>`;form('checkform',async data=>{await api('admin/contact-check',{...data,company_id:Number(b.dataset.check)});admin()})});form('dictionary',async b=>{await api('admin/dictionary',b);opts=await api('options');admin()});form('upload',async b=>{let f=b.file;if(f.size>100*1024*1024)throw Error('Файл завеликий');let buf=await f.arrayBuffer(),u=new Uint8Array(buf),parts=[];for(let i=0;i<u.length;i+=16384)parts.push(String.fromCharCode(...u.subarray(i,i+16384)));let checksum=[...new Uint8Array(await crypto.subtle.digest('SHA-256',buf))].map(x=>x.toString(16).padStart(2,'0')).join('');importDraft={file:btoa(parts.join('')),name:f.name,source:b.source,period:b.period,mapping:b.mapping?JSON.parse(b.mapping):{},checksum};let r=await api('admin/preview',importDraft);importDraft.token=r.token;el('preview').innerHTML=`<h3>Попередній перегляд</h3><p>Усього: ${r.total} · Валідні: ${r.valid} · Відхилені: ${r.rejected}</p><pre>${E(JSON.stringify(r.sample,null,2))}</pre><p>${E(r.errors.join('; '))}</p><button class="primary" id="commit" ${r.valid===0?'disabled':''}>Підтвердити імпорт</button>`;bind('commit',async()=>{await api('admin/import',importDraft);await admin()})})}
boot();

