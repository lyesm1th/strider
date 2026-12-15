'use strict';
const root=document.querySelector('#root'), userbox=document.querySelector('#user');let me,opts,detail,tab='Огляд',params=new URLSearchParams(location.hash.slice(1)),view='list',mapExtended=false,filtersOpen=false,land=[],mapBounds=readMapBounds(params.get('map_view'));const E=x=>String(x??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));const el=id=>document.getElementById(id);const statuses=['Новий','В роботі','Чекаємо','Опрацьований','Нецікавий','Передано в Bitrix'];const stages=['Невідомо','Роботи не почались — підтверджено','Підготовчі роботи','Будується','Призупинено','Завершено/введено'];const colors=['#a0bbdd','#e26976','#e7bf75','#79c4a1','#aaa1b0'];
async function api(path,body){const r=await fetch('/api/'+path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const j=await r.json();if(!r.ok){const err=Error(j.error||'Помилка');err.status=r.status;throw err}return j}function showError(e){let x=el('objectDialog')?.open?el('objectError'):el('error');if(!x){x=document.createElement('p');x.id='error';root.prepend(x)}x.className='error';x.textContent=e.message||e}function bind(id,fn){const x=el(id);if(x)x.addEventListener('click',async ev=>{try{await fn(ev)}catch(e){showError(e)}})}function form(id,fn){const x=el(id);if(x)x.addEventListener('submit',async ev=>{ev.preventDefault();try{await fn(Object.fromEntries(new FormData(x)))}catch(e){showError(e)}})}function set(k,v){params.delete(k);for(const a of Array.isArray(v)?v:[v])if(a)params.append(k,a);params.delete('page');refresh()}function kv(k,v){return `<div class="kv">${E(k)}<b>${E(v||'Немає даних')}</b></div>`}function options(a,value){return a.map(v=>`<option ${String(v)===String(value)?'selected':''}>${E(v)}</option>`).join('')}function sel(k,title,values,multi=false){let v=params.getAll(k);return `<label>${E(title)}<select data-filter="${k}" ${multi?'multiple size="3"':''}><option value="" ${!v.length?'selected':''}>Усі</option>${values.map(x=>`<option value="${E(x)}" ${v.includes(String(x))?'selected':''}>${E(x)}</option>`).join('')}</select></label>`}function safeURL(s){try{let u=new URL(s);return ['http:','https:'].includes(u.protocol)?u.href:''}catch{return ''}}function badge(s){return `<span class="pill">${E(s)}</span>`}
const roleNames={manager:'Менеджер',leader:'Керівник',admin:'Адміністратор'};
const paths={all:'<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M3 9h18M9 9v11"/>',new:'<path d="M12 3 3 8l9 5 9-5-9-5ZM3 12l9 5 9-5M3 16l9 5 9-5"/>',mine:'<rect x="3" y="7" width="18" height="14" rx="3"/><path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M3 12h18"/>',today:'<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M7 3v4m10-4v4M3 10h18M8 15l3 3 5-5"/>',late:'<path d="M10.3 4.5 2.8 18a2 2 0 0 0 1.8 3h14.8a2 2 0 0 0 1.8-3L13.7 4.5a2 2 0 0 0-3.4 0ZM12 9v5m0 3v.1"/>',changes:'<path d="M3 12a9 9 0 1 0 3-6.7L3 8m0-5v5h5m4-1v5l3 2"/>',pin:'<path d="M20 10c0 5-8 11-8 11S4 15 4 10a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="2.7"/>',building:'<rect x="3" y="8" width="18" height="13" rx="2"/><path d="M3 8l9-5 9 5M8 21v-8h8v8M8 16h8"/>',factory:'<path d="M3 21V11l6-4v5l6-5v5l6-4v13H3ZM7 17h2m3 0h2m3 0h2"/>',search:'<circle cx="10.7" cy="10.7" r="6.7"/><path d="m16 16 5 5"/>',list:'<path d="M8 6h13M8 12h13M8 18h13M3 6h.1M3 12h.1M3 18h.1"/>',map:'<path d="m3 5 6-2 6 2 6-2v16l-6 2-6-2-6 2V5Zm6-2v16m6-14v16"/>'};
function icon(key){return `<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[key]||paths.all}</svg>`}
const queueItems=[['','Усі об’єкти','all'],['new','Нові','new'],['priority','Пріоритетні','pin'],['mine','Мої в роботі','mine'],['today','Перевірити сьогодні','today'],['late','Прострочено','late'],['changes','Зміни по моїх об’єктах','changes']];
const filterNames={owner:'Відповідальний',feed:'З живого реєстру',added_month:'Місяць додавання',q:'Пошук',queue:'Черга',region:'Регіон',locality:'Населений пункт',category:'Тип',status:'Опрацювання',stage:'Стадія',sort:'Сортування',source:'Джерело',work_type:'Роботи',consequence:'Клас наслідків',type:'Документ',state:'Стан документа',no_coords:'Без координат',no_contact:'Без контакту',unknown_date:'Невідома дата',archived:'Архів',exclude_category:'Виключено',bbox:'Область карти',issued_from:'Дозвіл від',issued_to:'Дозвіл до',start_date_from:'Старт від',start_date_to:'Старт до',changed_from:'Зміни від',changed_to:'Зміни до',next_action_from:'Дія від',next_action_to:'Дія до'};
function badgeStatus(s){return `<span class="pill status-${statuses.indexOf(s)}">${E(s)}</span>`}
// Keep the installed app shell at its current scale. Ordinary browser tabs retain
// browser accessibility shortcuts, except wheel events directly over the map.
let nativeWorkspace=false;
try{
 if(new URLSearchParams(location.search).get('desktop')==='1')sessionStorage.setItem('strider.desktop','1');
 nativeWorkspace=sessionStorage.getItem('strider.desktop')==='1';
}catch{}
if(nativeWorkspace){
 window.addEventListener('wheel',ev=>{if(ev.ctrlKey||ev.metaKey)ev.preventDefault()},{passive:false});
 window.addEventListener('keydown',ev=>{
  if((ev.ctrlKey||ev.metaKey)&&!ev.altKey&&(['+','=','-','_','0'].includes(ev.key)||['NumpadAdd','NumpadSubtract','Numpad0'].includes(ev.code)))ev.preventDefault();
 },{capture:true});
}
document.addEventListener('keydown',e=>{if(!el('objectDialog')?.open&&(e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){const field=document.querySelector('#search input');if(field){e.preventDefault();field.focus()}}});
async function boot(){try{me=await api('me');opts=await api('options');try{const outline=await fetch('/land.json').then(r=>r.ok?r.json():[]);land=Array.isArray(outline)?outline:[]}catch{};userbox.innerHTML=`<span class="muted">${E(me.name)} · ${E(roleNames[me.role]||me.role)}</span> ${me.team?'<button id="myActions">Мої задачі</button>':''}<button id="logout">Вийти</button>`;bind('logout',async()=>{if(me.team&&pendingTeamNotes().length&&!confirm('На цьому пристрої є ще не надіслані коментарі. Вони лишаться для вашого облікового запису. Вийти?'))return;await api('logout',{});location.reload()});await refresh();if(me.team){bind('myActions',showMyActions);tickTeam()}}catch(e){form('login',async b=>{await api('login',b);location.reload()})}}
function navigateList(){return refresh().then(()=>window.scrollTo(0,0))}
async function refresh(){destroyRoadMap();detail=null;history.replaceState(null,'','#'+params.toString());let d=await api('objects?'+params),saved=await api('filters');root.innerHTML=`<div class="workspace"><aside class="sidebar glass"><span class="eyebrow">НАВІГАЦІЯ</span><div class="queues">${queueItems.map(([k,t,i])=>`<button data-queue="${k}" class="${(params.get('queue')||'')===k?'active':''}" aria-pressed="${(params.get('queue')||'')===k}">${icon(i)}<span>${t}</span></button>`).join('')}</div><div class="sidebar-bottom"><span class="eyebrow">ПОТОЧНА ВИБІРКА</span><div>${icon('building')}<span>Об’єкти</span><b>${d.total}</b></div><div>${icon('pin')}<span>Без координат</span><b>${d.missing}</b></div></div></aside><div class="workspace-main"><div class="toolbar topbar"><div style="flex:1"><h1>Об’єкти</h1>${!me.demo?'<button id="registry" class="primary">Пошук у ЄДЕССБ</button>':''}<p class="muted">Історична база будівництва та робочі перевірки</p></div>${me.role==='admin'?'<details class="admin-tools"><summary>Інструменти адміністратора</summary><button id="admin" type="button">Відкрити панель</button></details>':''}<a id="export" href="/api/export?${E(params.toString())}">Експорт CSV</a></div>${me.demo?'<div class="notice">ДЕМОРЕЖИМ · усі об’єкти та адреси умовні</div>':''}<form id="search" class="toolbar searchbar"><div class="searchfield">${icon('search')}<input name="q" aria-label="Пошук об’єктів" placeholder="Назва, адреса, документ, компанія, ЄДРПОУ" value="${E(params.get('q')||'')}"><kbd>Ctrl K</kbd></div><button class="primary">Знайти</button><button type="button" id="more">${filtersOpen?'Менше фільтрів':'Усі фільтри'}</button><button type="button" id="reset">Скинути</button></form><div class="filters">${sel('region','Регіон',opts.region)}${sel('category','Тип об’єкта',opts.category)}${sel('status','Опрацювання',statuses)}${sel('stage','Стадія',stages)}${sel('added_month','Місяць додавання',d.months||[])}<label>Сортування<select data-filter="sort"><option value="issued">Дата дозволу</option><option value="added">Нові за датою додавання</option><option value="priority">Пріоритетні першими</option><option value="changed">Остання зміна</option><option value="next">Наступна дія</option><option value="name">Назва</option></select></label></div>${filtersOpen?`<div class="panel section"><div class="grid">${sel('locality','Населений пункт',opts.locality,true)}${sel('work_type','Вид робіт',opts.work_type,true)}${sel('consequence','Клас наслідків',[...opts.consequence,'Невідомо'],true)}${sel('source','Джерело',opts.source,true)}${sel('type','Тип документа',opts.type,true)}${sel('state','Стан документа',opts.state,true)}${sel('region','Регіони',opts.region,true)}${sel('category','Типи',opts.category,true)}${sel('exclude_category','Виключити типи',opts.category,true)}${sel('status','Стани опрацювання',statuses,true)}${['issued','start_date','changed','next_action'].map((k,i)=>`<div><small>${['Дозвіл','Фактичний старт','Зміна','Наступна дія'][i]}</small><label>Від<input type="date" data-filter="${k}_from" value="${E(params.get(k+'_from')||'')}"></label><label>До<input type="date" data-filter="${k}_to" value="${E(params.get(k+'_to')||'')}"></label></div>`).join('')}<label><span>Без координат</span><input type="checkbox" data-filter="no_coords" ${params.has('no_coords')?'checked':''}></label><label><span>Без контакту</span><input type="checkbox" data-filter="no_contact" ${params.has('no_contact')?'checked':''}></label><label><span>Невідома дата дозволу</span><input type="checkbox" data-filter="unknown_date" ${params.has('unknown_date')?'checked':''}></label><label><span>Включити архів</span><input type="checkbox" data-filter="archived" ${params.has('archived')?'checked':''}></label></div></div>`:''}<div class="toolbar"><button id="pilot">Пілот · склади та промисловість</button><button id="savefilter">Зберегти фільтр</button><select id="saved"><option value="">Збережені набори</option>${saved.map(s=>`<option value="${E(s.query)}">${E(s.name)}</option>`).join('')}</select></div><p id="regionalstatus" class="notice" role="status" hidden></p><div class="meta">${[...params].filter(([k])=>!['page','map_view'].includes(k)).map(([k,v])=>`<span class="pill">${E(filterNames[k]||k)}${['no_coords','no_contact','unknown_date','archived'].includes(k)?'':': '+E(v)}</span>`).join('')}<strong>${d.total} об’єктів</strong> · ${d.missing} без координат</div><div class="mobile-toggle"><button id="listview" aria-pressed="${view==='list'}">${icon('list')} Список</button><button id="mapview" aria-pressed="${view==='map'}">${icon('map')} Карта</button></div><p id="error" role="alert"></p><div class="split${mapExtended?' map-extended':''}" data-view="${view}"><section class="panel list"><div class="listhead"><h2>Реєстр</h2><span class="pill">${d.total}</span></div>${d.items.length?d.items.map(o=>`<button class="item" data-id="${o.id}"><span class="object-icon">${icon((o.manual_category||o.category)==='Промисловість'?'factory':'building')}</span><div class="item-body"><div class="meta">${badgeStatus(o.status)} ${E(o.manual_category||o.category||'Невідомий тип')}</div><strong>${o.priority?'★ ':''}${E(o.title||'Без назви')}</strong><span class="muted">${E(o.address||'Адреса невідома')}</span><div class="meta"><span>Дозвіл: ${E(o.issued||'невідомо')}</span><span>Стадія: ${E(o.stage)}</span>${o.next_action?`<span>Дія: ${E(o.next_action)}</span>`:''}</div></div><span class="chevron" aria-hidden="true">›</span></button>`).join(''):'<div class="empty">Немає об’єктів за вибраними фільтрами. Скиньте частину фільтрів або імпортуйте дані.</div>'}<div class="pager"><button id="prev" ${d.page<=1?'disabled':''}>Назад</button><small>Сторінка ${d.page}</small><button id="next" ${d.page*30>=d.total?'disabled':''}>Далі</button></div></section><section class="panel map"><div class="maphead"><div><strong>Карта об’єктів</strong><div class="muted" id="mapModeStatus" role="status"></div></div><button id="mapExpand" type="button" aria-pressed="${mapExtended}">${mapExtended?'Карта і список':'Розгорнути карту'}</button></div><div id="mapcanvas"></div><div class="section"><div class="meta">${statuses.map((s,i)=>`<span style="color:${colors[i]}">● ${s}</span>`).join('')}</div><small>У всій вибірці без координат: ${d.missing}</small></div></section></div></div></div>`;
 document.querySelectorAll('[data-filter]').forEach(x=>x.addEventListener('change',()=>set(x.dataset.filter,x.type==='checkbox'?(x.checked?'1':''):x.multiple?[...x.selectedOptions].map(o=>o.value):x.value)));let sort=document.querySelector('[data-filter=sort]');sort.value=params.get('sort')||'issued';document.querySelectorAll('[data-queue]').forEach(x=>x.addEventListener('click',()=>set('queue',x.dataset.queue)));document.querySelectorAll('[data-id]').forEach(x=>x.addEventListener('click',()=>openObject(x.dataset.id)));form('search',b=>set('q',b.q));bind('more',()=>{filtersOpen=!filtersOpen;refresh()});bind('registry',registryScreen);bind('reset',()=>{params=new URLSearchParams();mapBounds=readMapBounds();refresh()});bind('pilot',async()=>{const scope=await api('team-scope');const regions=scope.regions||[];if(regions.length!==3)throw Error('Три області пілоту ще не налаштовано.');params=new URLSearchParams();for(let x of regions)params.append('region',x);for(let x of ['Склад/логістика','Промисловість'])params.append('category',x);refresh()});bind('savefilter',async()=>{let name=prompt('Назва набору');if(name){await api('filters',{name,query:params.toString()});refresh()}});el('saved').onchange=e=>{if(e.target.value){params=new URLSearchParams(e.target.value);mapBounds=readMapBounds(params.get('map_view'));refresh()}};bind('prev',()=>{params.set('page',d.page-1);refresh()});bind('next',()=>{params.set('page',d.page+1);refresh()});bind('listview',()=>{view='list';document.querySelector('.split').dataset.view=view;el('listview').setAttribute('aria-pressed','true');el('mapview').setAttribute('aria-pressed','false')});bind('mapview',()=>{view='map';document.querySelector('.split').dataset.view=view;el('listview').setAttribute('aria-pressed','false');el('mapview').setAttribute('aria-pressed','true')});bind('admin',admin);bind('mapExpand',()=>{const b=el('mapExpand');mapExtended=!mapExtended;b.closest('.split').classList.toggle('map-extended',mapExtended);b.setAttribute('aria-pressed',mapExtended);b.textContent=mapExtended?'Карта і список':'Розгорнути карту'});drawMap();loadMap();renderBulkContacts();updateRegionalContacts(el('regionalstatus'), params.getAll('region'))}
const bulk={user:null,mode:false,ids:new Set(),status:null,busy:false,error:'',serial:0,timer:0,watch:[],polls:0};
let syncBulkContacts=()=>{};
function bulkContactRow(button,id,title){
 const row=document.createElement('div');row.className='bulk-contact-row';
 const label=document.createElement('label');label.className='bulk-contact-check';label.hidden=!bulk.mode;
 const box=document.createElement('input');box.type='checkbox';box.dataset.bulkId=id;
 box.checked=bulk.ids.has(Number(id));box.disabled=!box.checked&&bulk.ids.size>=12;
 box.setAttribute('aria-label','Вибрати: '+(title||'об’єкт'));
 box.onchange=()=>{const id=Number(box.dataset.bulkId);if(!box.checked)bulk.ids.delete(id);else if(bulk.ids.size<12)bulk.ids.add(id);syncBulkContacts()};
 label.append(box);row.append(label,button);return row;
}
function renderBulkContacts(){
 const list=root.querySelector('section.list'),head=list?.querySelector('.listhead');if(!head||me?.demo)return;
 const s=bulk,endpoint='object-contact-batch',max=12;
 if(s.user!==me){clearTimeout(s.timer);s.serial++;s.user=me;s.mode=false;s.ids.clear();s.status=null;s.busy=false;s.error='';s.watch=[]}
 const holder=document.createElement('div');holder.className='bulk-contact-controls';
 holder.innerHTML='<button id="bulkToggle" type="button" aria-pressed="false"></button><div id="bulkControls" class="toolbar" hidden><strong id="bulkCount"></strong><button id="bulkStart" type="button">Знайти контакти</button><button id="bulkClear" type="button">Очистити вибір</button></div><div id="bulkResult" role="status" aria-live="polite"></div>';
 head.after(holder);
 const update=()=>{
  const toggle=el('bulkToggle');if(!toggle)return;
  toggle.textContent=s.mode?'Приховати вибір':'Вибрати для пошуку';toggle.setAttribute('aria-pressed',String(s.mode));el('bulkControls').hidden=!s.mode;
  el('bulkCount').textContent=`Вибрано ${s.ids.size} з ${max}`;el('bulkStart').disabled=s.busy||!s.ids.size;el('bulkClear').disabled=!s.ids.size;
  root.querySelectorAll('[data-bulk-id]').forEach(box=>{box.checked=s.ids.has(Number(box.dataset.bulkId));box.disabled=!box.checked&&s.ids.size>=max;box.parentElement.hidden=!s.mode});
 };
 const show=()=>{
  const node=el('bulkResult');if(!node)return;
  if(s.busy){node.textContent='Ставимо вибрані об’єкти в чергу…';return}
  if(s.error){node.textContent=s.error;return}
  if(!s.status){node.replaceChildren();return}
  const d=s.status,items=d.items||[],waiting=items.filter(r=>r.pending||r.companies_pending).length,n=items.reduce((a,r)=>a+(r.new_contacts?.length||0),0),open=node.firstElementChild?.open||n>0;
  const kind={phone:'телефон',email:'пошта',website:'сайт'};
  node.innerHTML=`<details ${open?'open':''}><summary>Об’єктів: ${E(d.objects??items.length)} · перевіряємо: ${waiting} · нових контактів: ${n}${d.skipped?' · пропущено: '+E(d.skipped):''}</summary>${items.map(r=>`<article class="note"><strong>${E(r.title||'Об’єкт')}</strong><small> · ${r.pending||r.companies_pending?'Перевіряємо':r.failed?'Частина джерел недоступна':'Перевірено'}</small>${(r.new_contacts||[]).map(c=>{const link=safeURL(c.url);return `<div>${E(c.role||'')}${c.role?' · ':''}${E(c.company||'')} · ${E(kind[c.kind]||'контакт')}: ${E(c.value)}${link?` · <a href="${E(link)}" target="_blank" rel="noopener noreferrer">Джерело</a>`:''}</div>`}).join('')}</article>`).join('')}</details>`;
 };
 const poll=serial=>{
  if(serial!==s.serial||!s.watch.length||!s.status?.items?.some(r=>r.pending||r.companies_pending))return;
  if(++s.polls>150){s.error='Перевірка ще триває. Натисніть «Знайти контакти», щоб знову переглянути стан.';show();return}
  s.timer=setTimeout(async()=>{
   if(serial!==s.serial||s.user!==me)return;
   try{const q=new URLSearchParams();s.watch.forEach(id=>q.append('id',String(id)));const data=await api(endpoint+'?'+q);if(serial!==s.serial)return;s.error='';s.status={...s.status,...data}}
   catch{if(serial===s.serial)s.error='Не вдалося оновити стан пошуку. Спробуємо ще раз.'}
   if(serial===s.serial){show();poll(serial)}
  },4000);
 };
  syncBulkContacts=update;
  for(const button of list.querySelectorAll('button[data-id]')){
   const anchor=document.createComment('batch selection');
   button.before(anchor);anchor.replaceWith(bulkContactRow(button,button.dataset.id,button.querySelector('strong')?.textContent?.trim()));
  }
 el('bulkToggle').onclick=()=>{s.mode=!s.mode;update()};el('bulkClear').onclick=()=>{s.ids.clear();update()};
 el('bulkStart').onclick=async()=>{
  if(s.busy||!s.ids.size)return;
  clearTimeout(s.timer);const serial=++s.serial;s.busy=true;s.error='';s.status=null;s.polls=0;s.watch=[...s.ids];update();show();
  try{const data=await api(endpoint,{ids:s.watch});if(serial!==s.serial)return;s.status=data;poll(serial)}
  catch(e){if(serial===s.serial)s.error=e.message}
  finally{if(serial===s.serial){s.busy=false;update();show()}}
 };
 update();show();
}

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
 destroyRoadMap();
 const selected=params.getAll('region');
 root.innerHTML=`<div class="card">
 <button id="registryback">← До об’єктів</button><h1>Оновлення ЄДЕССБ</h1>
 <section class="panel section"><h2>Живий реєстр</h2>
 <p>За замовчуванням: останні 30 днів, включно з сьогодні. Області перевіряються від свіжих дат до старих. Без вибору перевіряється вся Україна.</p>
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
 <p>Після тимчасової помилки повторюємо через 5, 10 і 15 секунд. Якщо картка не відкрилась, повертаємося до неї після восьми відомих записів поспіль або наприкінці області. Короткі картки й записи без підтвердженої області не зупиняють пошук і не створюють точок навмання. Якщо їх не доповнить архів або повторний запит, вони лишаться в ручній звірці.</p>
 <div class="toolbar"><button type="button" id="issueRefresh">Оновити список</button> <a href="/api/sweep-issues.csv" download>Завантажити CSV</a></div>
 <p id="issueStatus" role="status"></p><div id="issueList"></div></details>
 <section class="panel section"><h2>Офіційний архів</h2>
 <p>Портал публікує накопичувальний файл із зазначеним періодом. Перевірка читає лише каталог, а ZIP завантажується після підтвердження. Живий реєстр перевіряється окремо.</p>
 <div class="toolbar"><button id="checkarchive">Перевірити офіційний архів</button><button id="currentarchive" disabled>Імпортувати перевірений архів</button></div>
 <p id="archivemetadata" role="status"></p><p id="nationalstatus" role="status"></p></section>
 <section class="panel section"><div class="toolbar"><h2>Звіти</h2><button type="button" id="yearobjects">Об’єкти за 12 місяців</button></div><label>Місяць звіту<select id="nationalmonth"><option value="">Усі місяці</option></select></label><div id="nationalreports"></div></section>
 <details class="panel section"><summary>Історичний архів та додаткові об’єкти</summary>
 <p>Архів доповнює старі періоди, але не замінює оновлення живого реєстру.</p>
 <div class="toolbar"><button id="nationalrun">Імпортувати історичний архів</button><button id="freshchernihiv">Оновити додаткові об’єкти</button></div>
 <p id="extraStatus" role="status"></p></details></div>`;
 const f=el('sweepform'), statusBox=el('sweepstatus'), month=el('nationalmonth');
 let timer, active=null, reports=[], localError='', pollGeneration=0, checkedArchive=null, archiveBusy=false;
 function leave(query){
  pollGeneration++;clearTimeout(timer);
  if(query!==undefined)params=new URLSearchParams(query);
  return refresh();
 }
 bind('registryback',()=>leave());
 bindSweepIssues();
 bind('yearobjects',()=>{
  // The registry supplies today's Kyiv date. Clamp February 29 instead of
  // letting Date roll it into March in non-leap years.
  const [y,m,d]=me.today.split('-').map(Number);
  const max=new Date(Date.UTC(y-1,m,0)).getUTCDate();
  const from=new Date(Date.UTC(y-1,m-1,Math.min(d,max))).toISOString().slice(0,10);
  const q=new URLSearchParams({issued_from:from,issued_to:me.today,sort:'issued'});
  return leave(q);
 });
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
   const waitingArchive=active?.state==='queued'&&['queued','running'].includes(archive.job?.state);
   const examined=active?.areas.reduce((n,a)=>n+a.new+a.known+a.other+a.unresolved+(a.deferred||0),0)||0;
   statusBox.textContent=(localError?localError+' · ':'')+(active?`Живий реєстр: ${states[active.state]||active.state} · ${complete}/${active.areas.length} областей · ${added} нових · опрацьовано ${examined} · ${active.first} — ${active.last}`:'Живого оновлення ще немає.')+
    (waitingArchive?' · очікує завершення імпорту архіву':'')+(current?` · ${current.region} · ${current.day} · стор. ${current.page}`:'')+
    (!active?.error&&current?.reasons?.length?` · Переважна причина (${current.reasons[0].total}): ${current.reasons[0].label}`:'')+
    (active?.error?' · '+active.error:live.portal_hold?.label?' · '+live.portal_hold.label:'')+(remain===null?'':` · до планового запуску ${remain} дн.`);
   el('sweepareas').innerHTML=active&&active.areas.length?`<details><summary>Результати по областях</summary>${active.areas.map(a=>`<p>${E(a.region)} · ${E(labels[a.state]||a.state)} · ${a.new} нових · ${a.known} відомих${a.deferred?' · '+a.deferred+' відкладено':''}${a.unresolved?' · '+a.unresolved+' не звірено':''}${(a.reasons||[]).map(x=>`<br><small>${E(x.total)} · ${E(x.label)}</small>`).join('')}</p>`).join('')}</details>`:'';
   el('sweeprun').disabled=!!active&&['queued','running','report','paused'].includes(active.state);
   el('sweepresume').hidden=active?.state!=='paused';
   el('sweepresume').disabled=live.portal_hold?.kind==='rate_limit';
   reports=archive.reports||[];
   renderReports();
   const archiveRunning=!!archive.job&&['queued','running'].includes(archive.job.state);
   el('nationalrun').disabled=archiveRunning;
   el('currentarchive').disabled=archiveRunning||archiveBusy||!checkedArchive;
   el('nationalstatus').textContent=archive.job?registrySummary(archive.job):'Поточний архів ще не імпортовано.';
   el('freshchernihiv').disabled=['queued','running'].includes(extra.chernihiv?.state);
   el('extraStatus').textContent=extra.chernihiv?.id?'Додаткові об’єкти: '+(extra.chernihiv.error||extra.chernihiv.discovered+' додано'):'';
  }catch(e){if(f.isConnected&&epoch===pollGeneration){localError=e.message;statusBox.textContent=e.message}}
  if(f.isConnected&&epoch===pollGeneration)timer=setTimeout(()=>update(),6500);
 }
 f.onsubmit=e=>{e.preventDefault();const form=new FormData(f);update('live-sweep',{regions:form.getAll('region'),first:form.get('first'),last:form.get('last'),exhaustive:form.has('exhaustive')})};
 bind('sweepresume',()=>update('live-sweep',{resume:true}));
 bind('nationalrun',()=>update('national',{}));
 bind('checkarchive',async()=>{
  const b=el('checkarchive'),out=el('archivemetadata'),install=el('currentarchive');
  b.disabled=install.disabled=archiveBusy=true;checkedArchive=null;
  out.textContent='Перевіряю каталог без завантаження ZIP…';
  try{
   const c=await api('archive-check');
   if(c.demo){out.textContent='У деморежимі архів не завантажується.';return;}
   const period=p=>p?p.from+' — '+p.to:'період невідомий';
   const published=(c.version?'Версія '+c.version+' · ':'')+period(c.period);
   const local=c.installed?' · Локально: '+(c.installed.version?'версія '+c.installed.version+', ':'')+period(c.installed.period):'';
   checkedArchive=['first','unverified','available'].includes(c.state)?c:null;
   const intro={current:'Оновлень немає',older:'На порталі старіший період; імпорт не потрібен',first:'Архів готовий до імпорту',unverified:'Період збігається. Версію старого імпорту не зафіксовано',available:'Доступна інша версія архіву'};
   out.textContent=(intro[c.state]||'')+' · '+published+local;
  }catch(e){out.textContent=e.message;}finally{b.disabled=archiveBusy=false;await update();}
 });
 bind('currentarchive',async()=>{
  if(!checkedArchive)return;
  const c=checkedArchive;checkedArchive=null;
  el('currentarchive').disabled=true;
  await update('national',{current_only:true,archive_token:c.token});
 });
 bind('freshchernihiv',()=>update('fresh',{provider:'chernihiv'}));
 update();
}
function bindSweepIssues(){
 const panel=el('sweepissues'), box=el('issueList'), status=el('issueStatus'), refreshBtn=el('issueRefresh');
 let busy=false, cursor=null, loaded=false;
 const states={queued:'У черзі',running:'Перевіряється',retrying:'Очікує автоматичного повтору',manual_queued:'Ручний повтор у черзі',blocked:'Зупинено джерелом',retry:'Очікує повтору',retry_wait:'Очікує повтору',
  deferred:'Відкладено до завершальної перевірки',unresolved:'Потребує ручної звірки',manual:'Потребує ручної звірки',
  exhausted:'Потребує ручної звірки',resolved:'Звірено',assigned:'Прив’язано',done:'Звірено',failed:'Потребує ручної звірки'};
 const kinds={timeout:'Тайм-аут',connection:'З’єднання',server:'Тимчасова помилка реєстру',access_denied:'Доступ обмежено',format:'Формат картки',public_summary:'Джерело показує лише коротку картку',missing_region:'Не визначено область',region_mismatch:'Область не збігається',not_applicable:'Поза межами оновлення',network:'Помилка мережі',http:'Помилка реєстру',http_error:'Помилка реєстру',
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
const ownerPalette=['#22518c','#81419b','#087463','#a14427','#a72d67','#3c6240','#655028','#365b8f','#822d3c','#285d60'];
const ownerColor=id=>id==null?'#555b66':ownerPalette[(Number(id)-1)%ownerPalette.length];
const statusGlyph={'Новий':'•','В роботі':'▶','Чекаємо':'Ⅱ','Опрацьований':'✓','Нецікавий':'×','Передано в Bitrix':'⇥'};
const ownerLabel=id=>id==null?'Без відповідального':(opts.users.find(u=>u.id===id)?.name||'Користувач '+id);
const ROAD_TILES='https://tile.openstreetmap.org/{z}/{x}/{y}.png';
const ROAD_LIMIT=85.05;
let roadMap=null,roadPins=null,roadObserver=null,roadTimer=0,roadTimeout=0,roadUnavailable=false;
function roadPreferred(){try{return localStorage.getItem('strider.basemap')!=='offline'}catch{return true}}
function chooseRoad(on){try{localStorage.setItem('strider.basemap',on?'road':'offline')}catch{}}
window.addEventListener('offline',()=>{if(roadMap){roadUnavailable=true;drawMap();loadMap()}});
function destroyRoadMap(){
 if(!roadMap)return;
 clearTimeout(roadTimer);clearTimeout(roadTimeout);roadObserver?.disconnect();
 roadObserver=null;mapAbort?.abort();
 const old=roadMap;roadMap=null;roadPins=null;old.remove();
}
function rememberMap(b){
 mapBounds=b;
 params.set('map_view',b.join(','));
 history.replaceState(null,'','#'+params.toString());
 const boundsField=el('bbox');if(boundsField)boundsField.value=b.map(v=>Number(v.toFixed(6))).join(',');
}
function readRoadExtent(map){
 const b=map.getBounds();
 return [Math.max(-ROAD_LIMIT,b.getSouth()),Math.max(-180,b.getWest()),Math.min(ROAD_LIMIT,b.getNorth()),Math.min(180,b.getEast())];
}
function fitRoadExtent(map,b){
 const [s,w,n,e]=b;map.fitBounds([[Math.max(-ROAD_LIMIT,s),w],[Math.min(ROAD_LIMIT,n),e]],{animate:false});
}
function addRoadSurface(m){
 if(me.offline_map||!window.L||!roadPreferred()||roadUnavailable||navigator.onLine===false||!m.clientWidth)return false;
 const svg=m.querySelector('svg'),pane=document.createElement('div');pane.id='roadMap';pane.setAttribute('aria-label','Дорожня карта об’єктів');
 svg.replaceWith(pane);
 const map=L.map(pane,{zoomControl:false,attributionControl:true,minZoom:4,maxZoom:19,zoomSnap:.25,zoomDelta:.75,maxBounds:[[-75,-170],[75,170]],maxBoundsViscosity:.9});
 roadMap=map;roadPins=L.layerGroup().addTo(map);
 map.attributionControl.setPrefix(false);
 L.control.scale({imperial:false}).addTo(map);
 fitRoadExtent(map,mapBounds);
 rememberMap(readRoadExtent(map));
 const setHint=text=>{const x=el('mapModeStatus');if(x&&roadMap===map)x.textContent=text};
 setHint('Завантажуємо дороги й вулиці…');
 const tiles=L.tileLayer(ROAD_TILES,{maxZoom:19,noWrap:true,keepBuffer:0,updateWhenIdle:true,referrerPolicy:'origin',attribution:'© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors'});
 let received=false,errors=0;
 function fallback(){
  if(roadMap!==map||received)return;
  roadUnavailable=true;drawMap();loadMap();
 }
 tiles.on('tileload',()=>{
  if(roadMap!==map)return;received=true;clearTimeout(roadTimeout);
  setHint('Дорожня карта · дороги й вулиці');
 });
 tiles.on('tileerror',()=>{errors++;if(received)setHint('Дорожня карта · частина карти не завантажилась')});
 tiles.on('load',()=>{if(!received&&errors)queueMicrotask(fallback)});
 tiles.addTo(map);
 roadTimeout=setTimeout(fallback,9000);
 map.on('movestart',()=>{if(roadMap===map){clearTimeout(roadTimer);mapAbort?.abort()}});
 map.on('moveend',()=>{
  if(roadMap!==map)return;
  clearTimeout(roadTimer);
  roadTimer=setTimeout(()=>{
   if(roadMap!==map||!pane.isConnected)return;
   const b=readRoadExtent(map);
   if(b.some((v,i)=>Math.abs(v-mapBounds[i])>1e-6))el('cluster')?.replaceChildren();
   rememberMap(b);loadMap();
  },115);
 });
 if(typeof ResizeObserver!=='undefined'){
  roadObserver=new ResizeObserver(()=>{if(roadMap===map&&pane.clientWidth)map.invalidateSize({pan:false,debounceMoveend:true})});
  roadObserver.observe(pane);
 }
 return true;
}
function drawRoadPins(data,bounds){
 const layer=roadPins;if(!layer)return;
 layer.clearLayers();
 for(const g of data.groups){
  const label=mapPinLabel(g);
  const color=g.mixed_owner?'#34394a':ownerColor(g.owner);
  const value=g.size>1?(g.size>999?'999+':g.size):(statusGlyph[g.status]||'?');
  const side=g.size>1?32:24;
  const icon=L.divIcon({className:'road-pin'+(g.priority?' priority':''),iconSize:[side,side],iconAnchor:[side/2,side/2],html:`<span style="background:${color}">${E(value)}</span>`});
  const marker=L.marker([g.lat,g.lon],{icon,title:label,autoPanOnFocus:false}).addTo(layer);
  const node=marker.getElement();if(node)node.setAttribute('aria-label',label);
  marker.on('click',()=>g.size===1?openObject(g.id):openCluster(g,bounds));
 }
}
function mapPinLabel(g){return (g.size>1?g.size+' об’єктів':(g.title||'Об’єкт без назви')+' · '+g.status)+(g.mixed_owner?' · різні відповідальні':' · '+ownerLabel(g.owner))}
async function loadMap(){
 const roads=roadMap;
 const marker=roads?.getContainer()||el('viewportMarkers'),txt=el('viewportStatus');
 if(!marker||!txt)return;
 mapAbort?.abort();mapAbort=new AbortController();
 const request=++mapRequest,bounds=[...mapBounds];
 txt.textContent='Завантажуємо об’єкти…';
 try{
  const data=await readMap(mapURL(bounds),mapAbort.signal);
  if(request!==mapRequest||!marker.isConnected)return;
  txt.textContent=data.mapped?'Об’єктів у видимій ділянці: '+data.mapped.toLocaleString('uk-UA'):'У видимій ділянці немає об’єктів за цими фільтрами.';
  if(roads&&roadMap===roads){drawRoadPins(data,bounds);return}
  const [s,w,n,e]=bounds;
  marker.innerHTML=data.groups.map((g,i)=>{
   const x=40+(g.lon-w)/(e-w)*520,y=360-(g.lat-s)/(n-s)*320;
   const label=mapPinLabel(g);
   const color=g.mixed_owner?'#34394a':ownerColor(g.owner);
   const value=g.size>1?(g.size>999?'999+':g.size):(statusGlyph[g.status]||'?');
   return `<g class="point" data-group="${i}" tabindex="0" role="button" aria-label="${E(label)}"><circle cx="${x}" cy="${y}" r="${g.size>1?12:8}" fill="${color}" stroke="${g.priority?'#ffcc63':'white'}" stroke-width="${g.priority?3:2}"/><text x="${x}" y="${y+3}" fill="white" font-size="9" text-anchor="middle">${value}</text><title>${E(label)}</title></g>`;

  }).join('');
  marker.querySelectorAll('[data-group]').forEach(node=>{
   const g=data.groups[Number(node.dataset.group)];
   const choose=()=>g.size===1?openObject(g.id):openCluster(g,bounds);
   node.onclick=choose;node.onkeydown=ev=>{if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();choose()}};
  });
 }catch(e){if(e.name!=='AbortError'&&marker.isConnected&&request===mapRequest){txt.textContent=e.message;const retry=document.createElement('button');retry.textContent='Повторити';retry.onclick=loadMap;txt.append(' ',retry)}}
}
function moveMap(b){
 const focused=el('mapcanvas')?.querySelector('svg')===document.activeElement;
 const safe=readMapBounds(b);
 if(roadMap){fitRoadExtent(roadMap,safe);return}
 rememberMap(safe);
 drawMap();loadMap();
 if(focused)el('mapcanvas')?.querySelector('svg')?.focus({preventScroll:true});
}
function cameraBounds(source,f=1,u=.5,v=.5,dx=0,dy=0){
 const [s,w,n,e]=source,h=n-s,b=e-w;
 const hh=f===1?h:Math.max(.001,Math.min(28,h*f)),bb=f===1?b:Math.max(.0015,Math.min(50,b*f));
 const ns=Math.min(90-hh,Math.max(-90,s+v*(h-hh)+dy));
 const nw=Math.min(180-bb,Math.max(-180,w+u*(b-bb)+dx));
 return [ns,nw,ns+hh,nw+bb];
}
function zoomMap(f,center=null){
 const [s,w,n,e]=mapBounds;
 moveMap(cameraBounds(mapBounds,f,.5,.5,
  center?center[1]-(w+e)/2:0,center?center[0]-(s+n)/2:0));
}
function installMapNavigation(svg,bounds){
 const layers=svg.querySelectorAll('#mapMotion,#viewportMarkers');
 let target=bounds,gesture=null,timer=0,suppressClick=false;
 const clamp=(n,lo,hi)=>Math.min(hi,Math.max(lo,n));
 function point(ev){
  const ctm=svg.getScreenCTM();
  if(!ctm)return null;
  const p=new DOMPoint(ev.clientX,ev.clientY);
  return p.matrixTransform(ctm.inverse());
 }
 function anchor(ev){
  const q=point(ev);
  return q&&q.x>=40&&q.x<=560&&q.y>=40&&q.y<=360?q:null;
 }
 function preview(b){
  target=b;
  const [s,w,n,e]=bounds,[ts,tw,tn,te]=b;
  const x=(e-w)/(te-tw),y=(n-s)/(tn-ts);
  for(const layer of layers)layer.setAttribute('transform',`matrix(${x} 0 0 ${y} ${40*(1-x)+(w-tw)/(te-tw)*520} ${360*(1-y)+(ts-s)/(tn-ts)*320})`);
 }
 function commit(){
  clearTimeout(timer);timer=0;
  if(!svg.isConnected||target===bounds)return;
  moveMap(target);
 }
 function onwheel(ev){
  const q=anchor(ev);
  if(!q||!ev.deltaY)return;
  ev.preventDefault();
  if(gesture)return;
  const dy=ev.deltaY*(ev.deltaMode===1?16:ev.deltaMode===2?260:1);
  preview(cameraBounds(target,Math.exp(clamp(dy,-340,340)*.0025),(q.x-40)/520,(360-q.y)/320));
  clearTimeout(timer);
  // Animate every wheel step locally, request new points once the gesture ends.
  timer=setTimeout(commit,155);
 }
 svg.addEventListener('wheel',onwheel,{passive:false});
 svg.addEventListener('dblclick',ev=>{
  const q=anchor(ev);if(!q||ev.target.closest('[data-group]'))return;
  ev.preventDefault();
  preview(cameraBounds(target,.56,(q.x-40)/520,(360-q.y)/320));
  commit();
 });
 svg.addEventListener('pointerdown',ev=>{
  if(!ev.isPrimary||ev.button!==0||gesture)return;
  const start=anchor(ev);if(!start)return;
  suppressClick=false;
  clearTimeout(timer);timer=0;
  gesture={id:ev.pointerId,start,ox:ev.clientX,oy:ev.clientY,base:target,moving:false};
 });
 svg.addEventListener('pointermove',ev=>{
  if(!gesture||gesture.id!==ev.pointerId)return;
  const next=point(ev);if(!next)return;
  if(!gesture.moving){
   if(Math.hypot(ev.clientX-gesture.ox,ev.clientY-gesture.oy)<4)return;
   gesture.moving=true;
   svg.setPointerCapture(ev.pointerId);
   svg.classList.add('dragging');
  }
  const [s,w,n,e]=gesture.base;
  preview(cameraBounds(gesture.base,1,.5,.5,-(next.x-gesture.start.x)*(e-w)/520,(next.y-gesture.start.y)*(n-s)/320));
 });
 function end(ev,cancel=false){
  if(!gesture||gesture.id!==ev.pointerId)return;
  const g=gesture;gesture=null;svg.classList.remove('dragging');
  suppressClick=g.moving;
  if(cancel)preview(g.base);
  // Let click dispatch after pointerup, before replacing the marker DOM.
  if(g.moving||target!==bounds)timer=setTimeout(commit,0);
 }
 svg.addEventListener('pointerup',ev=>end(ev));
 svg.addEventListener('pointercancel',ev=>end(ev,true));
 svg.addEventListener('lostpointercapture',ev=>end(ev,true));
 svg.addEventListener('pointerleave',ev=>{if(gesture&&!gesture.moving)end(ev,true)});
 svg.addEventListener('click',ev=>{
  if(suppressClick){ev.preventDefault();ev.stopPropagation();suppressClick=false}
 },{capture:true});
 svg.addEventListener('keydown',ev=>{
  if(ev.ctrlKey||ev.metaKey||ev.altKey||ev.target!==svg)return;
  const [s,w,n,e]=target;
  const pan={ArrowLeft:[-(e-w)*.20,0],ArrowRight:[(e-w)*.20,0],ArrowDown:[0,-(n-s)*.20],ArrowUp:[0,(n-s)*.20]};
  if(ev.key==='+'||ev.key==='=')preview(cameraBounds(target,.72));
  else if(ev.key==='-'||ev.key==='_')preview(cameraBounds(target,1/.72));
  else if(pan[ev.key])preview(cameraBounds(target,1,.5,.5,...pan[ev.key]));
  else if(ev.key==='Home')preview([44,22,53,41]);
  else return;
  ev.preventDefault();commit();
 });
}
function openCluster(g,bounds){
 const host=el('cluster');
 host.innerHTML=`<div class="toolbar"><strong>${g.size} об’єктів у групі</strong><button type="button" id="zoomCluster">Наблизити групу</button><button type="button" id="closeCluster">Закрити</button></div><div id="clusterRows" class="cluster-cards"></div><p id="clusterState" role="status"></p><button type="button" id="clusterMore" hidden>Ще об’єкти</button>`;
 const rows=el('clusterRows'),state=el('clusterState'),more=el('clusterMore');
 let cursor=0;
 async function page(){
  more.disabled=true;state.textContent='Завантажуємо список…';
  try{
   const d=await readMap(mapURL(bounds,{cell:g.gx+','+g.gy,after:cursor}));
   if(!rows.isConnected)return;
   const frag=document.createDocumentFragment();
   for(const x of d.items){
    const b=document.createElement('button');b.type='button';b.className='cluster-card';b.dataset.clusterId=x.id;
    const title=x.title||'Об’єкт без назви';
    const known=(label,found)=>`<span class="cluster-tag ${found?'is-found':'is-unknown'}" title="${found?'Є в завантажених даних':'Не знайдено в завантажених даних'}">${label}: ${found?'є':'не знайдено'}</span>`;
    b.innerHTML=`<span class="cluster-card-body"><strong title="${E(title)}">${E(title)}</strong><span class="cluster-card-meta"><span class="cluster-tag cluster-type">Тип: ${E(x.category||'невідомий')}</span>${known('Телефон підрядника',x.contractor_phone)}${known('ЄДРПОУ підрядника',x.contractor_code)}${!x.contractor_phone&&x.customer_phone?known('Телефон замовника',true):''}${x.document_cards>1?`<span class="cluster-tag">${E(x.document_cards)} картки з документами</span>`:''}</span></span><span aria-hidden="true" class="cluster-arrow">›</span>`;
    b.onclick=()=>openObject(x.id);frag.append(me.demo?b:bulkContactRow(b,x.id,title));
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
 destroyRoadMap();
 const bounds=mapBounds,[south,west,north,east]=bounds;
 const X=x=>40+(x-west)/(east-west)*520,Y=y=>360-(y-south)/(north-south)*320;
 m.innerHTML=`<svg viewBox="0 0 600 400" class="interactive-map" tabindex="0" role="group" aria-describedby="mapControls" aria-label="Координатна схема України"><defs><clipPath id="mapclip"><rect x="40" y="40" width="520" height="320"/></clipPath></defs><rect x="40" y="40" width="520" height="320" fill="#1d232e" stroke="#3f4551"/><g clip-path="url(#mapclip)"><g id="mapMotion"><path fill="#323b43" stroke="#69747e" stroke-width="1" fill-rule="evenodd" d="${land.map(r=>r.map(([lon,lat],i)=>(i?'L':'M')+X(lon).toFixed(1)+' '+Y(lat).toFixed(1)).join(' ')+' Z').join(' ')}"/>${[['Львів',49.84,24.03],['Вінниця',49.23,28.47],['Київ',50.45,30.52],['Одеса',46.48,30.73],['Дніпро',48.46,35.05],['Харків',49.99,36.23]].map(([n,lat,lon])=>`<text x="${X(lon)+9}" y="${Y(lat)-7}" font-size="11" fill="#ccd1dc">${n}</text>`).join('')}</g></g><g aria-hidden="true" pointer-events="none">${Array.from({length:7},(_,i)=>`<path d="M40 ${40+i*53.3}H560" stroke="#434b58"/><text x="4" y="${44+i*53.3}" font-size="11" fill="#aeb6c7">${(north-i*(north-south)/6).toFixed(1)}°</text>`).join('')}${Array.from({length:8},(_,i)=>`<path d="M${40+i*74.28} 40V360" stroke="#434b58"/><text x="${28+i*74.28}" y="380" font-size="11" fill="#aeb6c7">${(west+i*(east-west)/7).toFixed(1)}°</text>`).join('')}</g><g clip-path="url(#mapclip)"><g id="viewportMarkers"></g></g></svg><div class="section"><div class="toolbar"><button type="button" id="basemapSwitch"></button><a id="mapReport" href="https://www.openstreetmap.org/fixthemap" rel="noopener noreferrer" target="_blank" hidden>Повідомити про помилку карти</a></div><p class="muted" id="mapControls">Перетягніть карту мишею або масштабуйте коліщатком. «Уся Україна» повертає загальний вигляд.</p><p id="viewportStatus" role="status"></p><label>Межі: південь, захід, північ, схід<input id="bbox" value="${E(bounds.join(','))}"></label><div class="toolbar"><button id="area">Фільтрувати список цією ділянкою</button><button id="areaReset">Уся Україна</button></div><div id="cluster"></div></div>`;
 // The map draws the same marker for every source; source remains on record details.
 const missingOnly=params.has('no_coords');
 el('viewportStatus').insertAdjacentHTML('afterend',
  '<div class="toolbar"><small>Без координат об’єкт залишається у списку. Точку за центром населеного пункту не підставляємо.</small><button id="mapMissing" type="button" aria-pressed="'+missingOnly+'">'+(missingOnly?'Показати всі об’єкти':'Показати об’єкти без координат')+'</button></div>');
 el('viewportStatus').insertAdjacentHTML('afterend',`<div class="toolbar"><label>Відповідальний на карті<select id="mapOwner"><option value="">Усі</option><option value="Невідомо">Без відповідального</option>${opts.users.map(u=>`<option value="${u.id}">${E(u.name)}</option>`).join('')}</select></label><label>Статус на карті<select id="mapStatus"><option value="">Усі</option>${(opts.status||statuses).map(v=>`<option value="${E(v)}">${E(v)}</option>`).join('')}</select></label></div><div class="toolbar" aria-label="Легенда карти"><small>Колір: відповідальний; символ: статус; золота рамка: пріоритет.</small>${Object.entries(statusGlyph).map(([st,g])=>`<small>${g} ${E(st)}</small>`).join('')}</div>`);
 for(const [id,key] of [['mapOwner','owner'],['mapStatus','status']]){
  const sel=el(id),current=params.getAll(key);
  if(current.length>1)sel.add(new Option('Кілька вибрано','multiple'));
  sel.value=current.length>1?'multiple':current[0]||'';
  sel.onchange=()=>{if(sel.value!=='multiple')return set(key,sel.value)};
 }
 bind('mapMissing',()=>{
  params.delete('bbox'); // A null coordinate cannot be inside a filtered viewport.
  view='list';
  return set('no_coords',missingOnly?'':'1');
 });
 const road=addRoadSurface(m);
 el('basemapSwitch').textContent=road?'Офлайн-схема':'Дорожня карта';
 el('basemapSwitch').hidden=!!me.offline_map;
 el('mapReport').hidden=!road;
 bind('basemapSwitch',()=>{chooseRoad(!road);roadUnavailable=false;drawMap();loadMap()});
 if(!road){
  el('mapModeStatus').textContent=roadUnavailable?'Дорожня карта недоступна. Локальні точки залишаються.':'Офлайн-схема · без доріг';
  installMapNavigation(m.querySelector('svg'),bounds);
 }
 bind('area',()=>{
  const b=el('bbox').value.split(',').map(Number);
  if(readMapBounds(b)!==b)throw Error('Невірні межі карти');
  mapBounds=b;params.set('map_view',b.join(','));set('bbox',b.join(','));
 });
 bind('areaReset',()=>{mapBounds=[44,22,53,41];params.delete('map_view');set('bbox','')});
}
let disposePicker=null;
function renderPicker(o){
 const host=el('pickmap');if(!host)return;
 const fields=el('pointform').elements;
 const coords=()=>{
  if(!fields.lat.value||!fields.lon.value)return null;
  const a=Number(fields.lat.value),b=Number(fields.lon.value);
  return Number.isFinite(a)&&Number.isFinite(b)&&Math.abs(a)<=90&&Math.abs(b)<=180?[a,b]:null;
 };
 const stored=coords(),available=window.L&&!me.offline_map&&navigator.onLine!==false;
 host.innerHTML=`<div class="picker-tools"><p id="picker-note"></p><button type="button" id="picker-recenter" ${available?'':'hidden'}>До вибраної точки</button><a id="picker-osm" target="_blank" rel="noopener noreferrer" hidden>Відкрити в OpenStreetMap ↗</a></div><div id="picker-road" role="region" aria-label="Розташування об’єкта на дорожній карті" ${available?'':'hidden'}></div><small id="picker-state" role="status"></small>`;
 const pane=el('picker-road'),link=el('picker-osm'),status=el('picker-state'),center=el('picker-recenter'),note=el('picker-note');
 let map,tileTimer,frame,received=false,active=true,draft=null;
 const update=()=>{
  const point=coords();
  note.textContent=stored?'Точка з картки. Натисніть на карту, щоб запропонувати уточнення.':'Координат у джерелі немає. За потреби виберіть точку вручну.';
  center.disabled=!point;
  link.hidden=!point;
  if(point)link.href=`https://www.openstreetmap.org/?mlat=${point[0]}&mlon=${point[1]}#map=17/${point[0]}/${point[1]}`;
  const edited=point&&(!stored||point.some((v,i)=>v!==stored[i]));
  if(draft){draft.remove();draft=null}
  if(map&&edited)draft=L.circleMarker(point,{radius:7,color:'#fff',weight:2,fillColor:'#2578db',fillOpacity:1,interactive:false}).addTo(map);
  if(edited)note.textContent='Синя точка ще не збережена. Вкажіть причину і підтвердьте її нижче.';
 };
 function failed(){
  if(!active||received||!map)return;
  clearTimeout(tileTimer);map.remove();map=null;pane.hidden=true;center.hidden=true;
  status.textContent='Дорожня карта не завантажилась. Можна ввести координати вручну.';
 }
 fields.lat.addEventListener('input',update);fields.lon.addEventListener('input',update);update();
 if(!available){status.textContent='Дорожня карта недоступна. Можна ввести координати вручну.';return}
 frame=requestAnimationFrame(()=>{
  if(!active||!pane.isConnected||!pane.clientWidth)return;
  map=L.map(pane,{minZoom:4,maxZoom:19,attributionControl:true,scrollWheelZoom:false});
  map.attributionControl.setPrefix(false);
  L.control.scale({imperial:false}).addTo(map);
  map.setView(stored||[48.7,31.2],stored?16:5);
  if(stored)L.circleMarker(stored,{radius:7,color:'#fff',weight:2,fillColor:'#e84c60',fillOpacity:1,interactive:false}).addTo(map);
  const tiles=L.tileLayer(ROAD_TILES,{maxZoom:19,noWrap:true,keepBuffer:0,updateWhenIdle:true,referrerPolicy:'origin',attribution:'© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors'});
  tiles.on('tileload',()=>{if(active){received=true;clearTimeout(tileTimer);status.textContent=''}});
  tiles.on('load',()=>{if(!received)queueMicrotask(failed)});
  status.textContent='Завантажуємо дороги й вулиці…';
  tileTimer=setTimeout(failed,9000);tiles.addTo(map);
  map.on('click',e=>{
   const p=e.latlng.wrap();fields.lat.value=p.lat.toFixed(6);fields.lon.value=p.lng.toFixed(6);
   fields.lat.dispatchEvent(new Event('input',{bubbles:true}));
  });
  center.onclick=()=>{const point=coords();if(point&&map)map.setView(point,17,{animate:false})};
  update();
 });
 disposePicker=()=>{active=false;cancelAnimationFrame(frame);clearTimeout(tileTimer);if(map)map.remove();map=null};
}
let objectRequest=0,objectReturnFocus=null,objectSaving=false,mapEdits=false;
function objectDialog(){
 let panel=el('objectDialog');
 if(panel)return panel;
 panel=document.createElement('dialog');panel.id='objectDialog';panel.setAttribute('aria-labelledby','objectHeading');
 document.body.append(panel);
 panel.addEventListener('input',ev=>{if(ev.target.matches('input:not([type=file]),textarea,select'))panel.dataset.unsaved='1'});
 panel.addEventListener('cancel',ev=>{ev.preventDefault();closeObject()});
 panel.addEventListener('close',()=>{
  if(panel.open)return;
  disposePicker?.();disposePicker=null;detail=null;panel.replaceChildren();
  if(objectReturnFocus?.isConnected)objectReturnFocus.focus({preventScroll:true});
  objectReturnFocus=null;
  if(mapEdits){mapEdits=false;loadMap()}
 });
 return panel;
}
function closeObject(){
 if(objectSaving)return showError(Error('Зачекайте, поки зміни збережуться.'));
 const panel=objectDialog();
 if(panel.dataset.unsaved==='1'&&!confirm('Закрити картку без збереження введених змін?'))return;
 objectRequest++;
 panel.close();
}
async function openObject(id){
 const request=++objectRequest,opener=document.activeElement;
 try{
  const record=await api('object/'+id);
  if(request!==objectRequest)return;
  const panel=objectDialog(),first=!panel.open;
  if(first)objectReturnFocus=opener;
  detail=record;tab='Огляд';renderDetail();
  if(first){panel.showModal();panel.scrollTop=0}
 }catch(e){if(request===objectRequest)showError(e)}
}
function updateVisibleObject(o){
 const card=root.querySelector('[data-id="'+Number(o.id)+'"]');
 const title=o.title||'Без назви',category=o.manual_category||o.category||'Невідомий тип';
 if(card){
  card.querySelector('.item-body strong').textContent=(o.priority?'★ ':'')+title;
  card.querySelector('.item-body .meta').innerHTML=badgeStatus(o.status)+' '+E(category);
 }
 const cluster=root.querySelector('[data-cluster-id="'+Number(o.id)+'"]');
 if(cluster){
  cluster.querySelector('strong').textContent=title;
  cluster.querySelector('strong').title=title;
  cluster.querySelector('.cluster-type').textContent='Тип: '+category;
 }
}
async function change(action,b={}){
 if(!detail||objectSaving)return;
 const before=detail,request=objectRequest;
 objectSaving=true;
 try{
  if(action==='note'&&me.team){await submitTeamNote(b.text);return}
  const updated=await api('object/'+before.id,{revision:before.revision,action,...b});
  if(request!==objectRequest)return;
  detail=updated;
  updateVisibleObject(updated);
  mapEdits=mapEdits||['status','owner','priority','archived','manual_lat','manual_lon'].some(k=>before[k]!==updated[k]);
  renderDetail();
 }finally{objectSaving=false}
}
const teamNoteKey=()=>`strider-team-notes:${me.workspace}:${me.id}`;
let teamPendingBusy=false,teamTimer;
function pendingTeamNotes(){try{const data=JSON.parse(localStorage.getItem(teamNoteKey())||'[]');return Array.isArray(data)?data:[]}catch{return []}}
function rememberTeamNotes(next){localStorage.setItem(teamNoteKey(),JSON.stringify(next))}
function teamQueueState(){
 const k=el('teamQueueState');if(!k)return;
 const n=pendingTeamNotes(),here=n.filter(x=>x.id===detail?.id);
 k.textContent=n.length?`Чекає надсилання з цього ПК: ${n.length}`:'';
 if(here.some(x=>x.issue))k.textContent+=' · '+here.find(x=>x.issue).issue;
}
async function submitTeamNote(text){
 text=String(text||'').trim();if(!text||text.length>10000)throw Error('Коментар: від 1 до 10 000 символів');
 const n=pendingTeamNotes();
 if(n.length>=30)throw Error('На цьому пристрої вже є 30 ненадісланих коментарів');
 const nonce=Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('');
 const o=detail;
 rememberTeamNotes([...n,{id:o.id,data:{action:'note',nonce,source:o.source,official_id:o.official_id,text}}]);
 const form=el('noteform');if(form)form.reset();
 teamQueueState();await flushTeamNotes(true)
}
async function flushTeamNotes(show=false){
 if(!me?.team||teamPendingBusy||!navigator.onLine)return;
 teamPendingBusy=true;
 try{
  for(const item of pendingTeamNotes()){
   if(item.issue&&!show)continue
   try{
    const result=await api('object/'+item.id,item.data);
    rememberTeamNotes(pendingTeamNotes().filter(x=>x.data.nonce!==item.data.nonce));
    if(show&&detail?.id===item.id){detail=result;renderDetail()}
   }catch(e){
    if(e.status===400||e.status===403||e.status===404||e.status===409){
     rememberTeamNotes(pendingTeamNotes().map(x=>x.data.nonce===item.data.nonce?{...x,issue:e.message}:x));
    }else break;
   }
  }
 }finally{teamPendingBusy=false;teamQueueState()}
}
function addTeamCardStatus(){
 if(!me.team)return;
 const holder=document.createElement('div');holder.className='toolbar';
 holder.innerHTML='<span id="teamQueueState" class="muted" role="status"></span><button id="teamRefreshCard" hidden>Оновити картку</button><button id="teamOfflineDrafts">Локальна черга</button>';
 el('tabbody').before(holder);
 bind('teamRefreshCard',async()=>{detail=await api('object/'+detail.id);renderDetail()});
 bind('teamOfflineDrafts',async()=>{
  const waiting=pendingTeamNotes();if(!waiting.length){alert('Ненадісланих коментарів немає.');return}
  const panel=document.createElement('dialog');
  panel.innerHTML='<h2>Ненадіслані коментарі на цьому ПК</h2>'+waiting.map(x=>`<article class="note"><p>${E(x.data.text)}</p><small>${E(x.issue||'Очікує зв’язку')}</small></article>`).join('')+'<button type="button" id="retryDrafts">Повторити</button> <button type="button" id="closeDrafts">Закрити</button>';
  document.body.append(panel);panel.addEventListener('close',()=>panel.remove());panel.querySelector('#closeDrafts').onclick=()=>panel.close();
  panel.querySelector('#retryDrafts').onclick=()=>{panel.close();flushTeamNotes(true)};panel.showModal()
 });teamQueueState()
}
async function showMyActions(){
 const x=await api('my-actions'),pane=document.createElement('dialog');
 pane.innerHTML='<h2>Мої задачі</h2>'+x.items.map(row=>'<article class="note"><button type="button" data-agenda="'+Number(row.object_id)+'">'+E(row.title||'Наступна дія')+'</button> <small>'+E(row.due<x.today?'Прострочено':row.due===x.today?'Сьогодні':row.due)+' · '+E(row.object_title)+' · '+E(row.region)+'</small></article>').join('')+
 (x.items.length?'':'<p>Немає відкритих задач.</p>')+(x.more?'<p>Показано перші 100 задач.</p>':'')+'<button type="button" id="agendaClose">Закрити</button>';
 document.body.append(pane);pane.addEventListener('close',()=>pane.remove());pane.querySelector('#agendaClose').onclick=()=>pane.close();
 pane.querySelectorAll('[data-agenda]').forEach(b=>b.onclick=async()=>{pane.close();await openObject(b.dataset.agenda);if(String(detail?.id)===b.dataset.agenda){tab='Опрацювання';renderDetail()}});
 pane.showModal()
}
async function tickTeam(){
 clearTimeout(teamTimer);
 try{
  if(!document.hidden&&navigator.onLine){
   await flushTeamNotes();
   const o=detail;if(o&&el('teamRefreshCard')){
    const v=await api('object-revision/'+o.id);
    if(detail?.id===o.id&&v.revision!==detail.revision)el('teamRefreshCard').hidden=false
   }
  }
 }catch{}finally{teamTimer=setTimeout(tickTeam,12000)}
}
window.addEventListener('online',()=>{if(me?.team)tickTeam()});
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
   const result=await api('permit-card/'+id,{});node.innerHTML=cardSummary(result);
   if(tab==='Компанії й контакти'&&detail?.id===o.id){const fresh=await api('object/'+o.id);if(node.isConnected&&detail?.id===o.id){detail=fresh;renderDetail()}}
  }catch(e){node.textContent=e.message}finally{b.disabled=false}};
 }
}
async function renderPhotos(host,oid){
 const path='object-photos/'+encodeURIComponent(oid);
 host.innerHTML='<h2>Фото об’єкта</h2><p id="photoStatus" role="status">Завантажуємо…</p><div id="photoList"></div>';
 const status=host.querySelector('#photoStatus'),list=host.querySelector('#photoList');
 let busy=false;
 async function reload(message=''){
  const x=await api(path);
  if(!host.isConnected)return;
  status.textContent=message;
  list.innerHTML=(x.items.length?`<div class="grid">${x.items.map((a,i)=>`<article class="note"><a href="/api/${path}/${E(a.id)}" target="_blank" rel="noopener"><img loading="lazy" decoding="async" style="max-width:100%;max-height:240px;object-fit:contain" src="/api/${path}/${E(a.id)}" alt="Фото об’єкта ${i+1}"></a><div>${E(a.created.slice(0,16).replace('T',' '))} UTC · <a href="/api/${path}/${E(a.id)}" download>Завантажити JPEG</a></div>
    ${a.can_delete?`<button type="button" data-photo-delete="${E(a.id)}">Видалити фото</button>`:''}</article>`).join('')}</div>`:'<p class="muted">Фото ще немає.</p>')+
    (x.writable?`<form id="photoUpload"><label>Додати фото<input type="file" accept="image/*" required></label><small>До 12 фото. Перед збереженням стискаємо до JPEG і видаляємо метадані.</small><button type="submit">Зберегти фото</button></form>`:'');
  list.querySelectorAll('[data-photo-delete]').forEach(b=>b.onclick=()=>{if(confirm('Видалити це фото?'))perform(()=>api(path+'/'+b.dataset.photoDelete,{action:'delete'}),'Фото видалено.')});
  const f=list.querySelector('#photoUpload');
  if(f)f.onsubmit=e=>{e.preventDefault();const file=f.querySelector('input').files[0];if(file)perform(async()=>api(path,{action:'upload',image:await compressObjectPhoto(file)}),'Фото збережено.')};
 }
 async function perform(fn,message){
  if(busy)return;
  busy=true;status.textContent='Зачекайте…';
  const buttons=[...list.querySelectorAll('button')];buttons.forEach(x=>x.disabled=true);
  try{await fn();await reload(message)}catch(e){status.textContent=e.message}
  finally{busy=false;buttons.forEach(x=>x.disabled=false)}
 }
 try{await reload()}catch(e){if(host.isConnected)status.textContent=e.message}
}
async function compressObjectPhoto(file){
 if(file.size>25*1024**2)throw Error('Виберіть зображення до 25 МіБ.');
 let image;
 try{image=await createImageBitmap(file)}catch{throw Error('Цей формат не вдалося відкрити. Спробуйте JPEG або PNG.')}
 try{
  if(!image.width||!image.height||image.width*image.height>50_000_000)throw Error('Роздільність фото завелика.');
  const canvas=document.createElement('canvas'), ctx=canvas.getContext('2d',{alpha:false});
  if(!ctx)throw Error('Не вдалося підготувати фото.');
  const factor=Math.min(1,1600/Math.max(image.width,image.height));canvas.width=Math.max(1,Math.round(image.width*factor));canvas.height=Math.max(1,Math.round(image.height*factor));
  ctx.fillStyle='#fff';ctx.fillRect(0,0,canvas.width,canvas.height);ctx.drawImage(image,0,0,canvas.width,canvas.height);
  for(const q of [.82,.68,.52]){
   const data=canvas.toDataURL('image/jpeg',q);
   if(data.startsWith('data:image/jpeg;base64,')&&data.length<2796200)return data.split(',')[1];
  }
  throw Error('Не вдалося стиснути фото до 2 МіБ.');
 }finally{image.close()}
}
function webContactSearch(q){return 'https://www.google.com/search?'+new URLSearchParams({q})}
function bindObjectContactSearch(host,o){
 const path='object-contact-search/'+Number(o.id),panel=host.querySelector('[data-lookup]'), btn=panel.querySelector('button'),
       status=panel.querySelector('[role=status]'), municipal=panel.querySelector('[data-municipal]');
 let generation=0,polled=0,lastChecked=null;
 const stop=()=>!panel.isConnected||detail?.id!==o.id;
 function render(result){
  let msg='';
  if(!result.total&&!result.companies_pending)msg='Документів ЄДЕССБ немає. Спробуйте додаткові джерела нижче.';
  else if(result.pending||result.companies_pending){
   const when=result.retry_at?new Date(result.retry_at).toLocaleString('uk-UA'):'';
   if(result.waiting_for_portal)msg='ЄДЕССБ тимчасово обмежила запити.'+(when?' Наступна спроба не раніше '+when+'.':'');
   else if(result.worker_state==='unavailable')msg='Запит збережено, але фоновий пошук не відповідає. Якщо він не відновиться, перезапустіть Strider із лаунчера.';
   else if(result.worker_state==='delayed')msg=result.worker_phase==='registry'?'Реєстр ще обробляє попередню операцію. Запит збережено у пріоритетній черзі.':'Попередній запит ще виконується. Запит збережено.';
   else if(result.running)msg=`Відкриваємо картку ЄДЕССБ. Перевірено ${result.checked} із ${result.total}.`;
   else if(when)msg='Запит у черзі. Наступна спроба не раніше '+when+'.';
   else msg=`Перевірено ${result.checked} із ${result.total}. У черзі: ${result.pending}.`;
  }
  else if(result.failed)msg=`Перевірено ${result.checked} із ${result.total}. Частину карток портал не відкрив.`;
  else if(result.unsearched)msg='Можна перевірити документи цього об’єкта, не запускаючи пошук по області.';
  else msg=`Перевірено документів: ${result.checked}. Доступні контакти показано нижче.`;
  if(result.companies_pending){
   if(!result.pending&&result.worker_state==='unavailable')msg='Запит збережено, але фоновий пошук не відповідає. Якщо він не відновиться, перезапустіть Strider із лаунчера.';
   else if(!result.pending&&result.worker_state==='delayed')msg='Попередня операція ще виконується. Запит збережено.';
   msg+=` Компаній у черзі: ${result.companies_pending}.`;
  }
  status.textContent=msg;btn.textContent=result.targeted||result.companies_pending?'Перевірити стан пошуку':'Знайти, до кого звернутися';
  btn.disabled=(!result.total&&!o.companies.some(x=>x.id))||!!o.archived;
  if(result.bitrix)host.querySelectorAll('[data-company-crm]').forEach(x=>x.hidden=false);
  municipal.innerHTML=result.municipal?.length?'<h3>Знайдені місцеві матеріали</h3>'+result.municipal.map(x=>
   `<div class="note">${E(x.source==='ovd'?'Оцінка впливу на довкілля':'Містобудівні умови')}${x.number?' · '+E(x.number):''}${x.name?`<div>${E(x.role)}: ${E(x.name)}${x.code?' · ЄДРПОУ '+E(x.code):''}</div>`:''}<a href="${E(safeURL(x.url))}" target="_blank" rel="noopener noreferrer">Відкрити джерело</a></div>`).join(''):'';
 }
 async function check(id,start=false){
  if(stop()||id!==generation)return;
  try{
   const result=await (start?api(path,{}):api(path));
   if(stop()||id!==generation)return;
   render(result);
   const signature=[result.checked,result.companies_checked,result.companies_pending].join(':');
   if(lastChecked!=null&&lastChecked!==signature){
    const fresh=await api('object/'+o.id);
    if(stop()||id!==generation)return;
    if(JSON.stringify([fresh.companies,fresh.contacts])!==JSON.stringify([o.companies,o.contacts])){
     // Don't wipe an in-progress manual contact entry.
     if(objectDialog().dataset.unsaved!=='1'){detail=fresh;renderDetail();return}
    }
   }
   lastChecked=signature;
   if((result.pending||result.companies_pending)&&++polled<=120)setTimeout(()=>check(id),result.waiting_for_portal?15000:4000);
  }catch(e){if(!stop()&&id===generation){status.textContent=e.message;btn.disabled=false}}
 }
 btn.onclick=()=>{const start=btn.textContent!=='Перевірити стан пошуку';btn.disabled=true;status.textContent=start?'Ставимо документи в чергу…':'Перевіряємо стан пошуку…';polled=0;check(++generation,start)};
 if(!me.demo)check(++generation);
 host.querySelectorAll('[data-company-crm]').forEach(button=>button.onclick=async()=>{
  const output=button.parentElement.querySelector('[data-crm-result]');
  button.disabled=true;output.textContent='Звіряємо ЄДРПОУ…';
  try{
   const x=await api(path+'/bitrix',{code:button.dataset.companyCrm});
   if(!button.isConnected)return;
   if(x.state==='missing')output.textContent='Компанію з таким ЄДРПОУ у доступних записах Bitrix не знайдено.';
   else if(x.state==='ambiguous')output.textContent='Є кілька збігів. Відкрийте Bitrix і звірте їх вручну.';
   else {
    const company=safeURL(x.url),owner=safeURL(x.assigned_url);
    output.innerHTML=`${company?`<a href="${E(company)}" target="_blank" rel="noopener noreferrer">${E(x.name||'Відкрити компанію в Bitrix')}</a>`:E(x.name||'Компанію знайдено')}${owner?` · <a href="${E(owner)}" target="_blank" rel="noopener noreferrer">Відповідальний у Bitrix</a>`:''}
      ${(x.phone||[]).map(v=>'<div>Робочий телефон у Bitrix: '+E(v)+'</div>').join('')}
      ${(x.email||[]).map(v=>'<div>Робоча пошта у Bitrix: '+E(v)+'</div>').join('')}`;
   }
  }catch(e){if(button.isConnected)output.textContent=e.message}
  finally{button.disabled=false}
 });
}
function renderContactPriority(o){
 const result=o.contact_priority||{},items=result.items||[];
 if(!items.length)return '';
 return `<section class="note"><h3>З кого почати</h3>
   ${!result.stage_verified?'<p class="muted">Стадію робіт не підтверджено нещодавно. Порядок нижче спирається на ролі в документах.</p>':''}
   <ol>${items.map(r=>`<li><strong>${E(r.name)}</strong> · ${E(r.role)}<div>${E(r.reason)}</div>
    ${r.phone||r.email?` <small>${r.phone?'Є робочий телефон':'Є робоча пошта'}</small>`:' <small>Прямий робочий контакт не підтверджено</small>'}
    ${safeURL(r.role_url)?` · <a href="${E(r.role_url)}" target="_blank" rel="noopener noreferrer">Роль за документом</a>`:''}</li>`).join('')}</ol></section>`;
}
function bindContactEvidence(container,o){
 const panel=container.querySelector('[data-evidence]');if(!panel)return;
 const endpoint='object-contact-evidence/'+Number(o.id),output=panel.querySelector('[data-evidence-output]'), status=panel.querySelector('[data-evidence-status]'),
       known=panel.querySelector('[data-known-evidence]'),form=panel.querySelector('form');
 let results=[],choices=[],busy=false;
 const active=()=>panel.isConnected&&detail?.id===o.id;
 const display=()=>{
  output.innerHTML=results.map(r=>{
   const link=safeURL(r.url),hits=Array.isArray(r.mentions)?r.mentions:[];
   return `<article class="note"><strong>${E(r.title||r.source||'Публічні відомості')}</strong>
    ${link?` · <a href="${E(link)}" target="_blank" rel="noopener noreferrer">${E(r.source||'Джерело')}</a>`:''}
    <p>${r.matched?'Зв’язок з об’єктом підтверджено.':'Не підтвердили зв’язок із цією забудовою.'} ${E(r.match_basis||'')}</p>
    ${hits.length?`<ul>${hits.map(x=>`<li>${E(x.category||x.label||'Обладнання')}: ${E(x.excerpt||'')}</li>`).join('')}</ul>`:r.matched?'<p>У перевіреному тексті згадок про ворота чи перевантажувальне обладнання не знайдено.</p>':''}
    ${r.tender_status==='unsuccessful'||r.tender_status==='cancelled'?'<p>Закупівля не завершилася договором. Учасники не вважаються підрядниками.</p>':''}
    ${(r.signed_contracts||[]).map(c=>`<p>Підписаний договір: ${E(c.name)} · ЄДРПОУ ${E(c.code)}${c.date?' · '+E(c.date):''}</p>`).join('')}
    ${(Array.isArray(r.limitations)?r.limitations:[r.limitations]).filter(Boolean).map(x=>`<small>${E(x)}</small>`).join(' ')}
    ${Array.isArray(r.documents)&&r.documents.length?`<ul>${r.documents.filter(d=>safeURL(d.url)).map(d=>`<li><a href="${E(d.url)}" target="_blank" rel="noopener noreferrer">${E(d.title||'Документ')}</a></li>`).join('')}</ul>`:''}</article>`;
  }).join('');
  known.hidden=!choices.length;known.disabled=busy;form.querySelector('button').disabled=busy;
 };
 async function inspect(urls){
  if(busy||!active())return;
  busy=true;display();status.textContent='Звіряємо публічні матеріали…';
  const errors=[];
  try{
   for(const url of urls){
    if(!active())return;
    try{const data=await api(endpoint,{url});if(!active())return;results=[data,...results.filter(r=>r.url!==data.url)];display()}
    catch(e){errors.push(e.message)}
   }
   status.textContent=errors.join(' ');
  }finally{busy=false;if(active())display()}
 }
 known.onclick=()=>inspect(choices);
 form.onsubmit=e=>{e.preventDefault();const url=new FormData(form).get('url');if(url)inspect([url])};
 panel.addEventListener('toggle',async()=>{
  if(!panel.open||panel.dataset.loaded)return;
  panel.dataset.loaded='1';
  try{const s=await api(endpoint);if(active()){choices=s.options||[];results=s.results||[];display()}}
  catch(e){if(active())status.textContent=e.message}
 });
}

function renderContacts(host,o){
 const labels={phone:'Телефон компанії',owner_phone:'Публічний робочий номер власника',email:'Робоча пошта',website:'Сайт компанії'};
 const order=['phone','owner_phone','email','website'], parties=new Map();
 o.companies.forEach((party,i)=>{
  const key=party.id||'candidate'+i,prior=parties.get(key);
  if(prior)prior.roles.push(party);else parties.set(key,{party,i,roles:[party]});
 });
 const cards=[...parties.values()].map(({party,i,roles})=>{
  const channel=o.contacts.filter(x=>party.id!=null&&x.company_id===party.id).sort((a,b)=>order.indexOf(a.kind)-order.indexOf(b.kind));
  const roleBadges=roles.map(x=>{const url=safeURL(x.role_url);return `<span class="contact-role">${E(x.role)}${url?` · <a href="${E(url)}" target="_blank" rel="noopener noreferrer">ЄДЕССБ ${E(x.document_number||'')}</a>`:''}</span>`}).join(' ');
  return `<article class="note"><strong>${E(party.name||'Назва не вказана')}</strong>
    <div class="contact-roles">${roleBadges} <small>ЄДРПОУ ${E(party.code||'не підтверджено')}</small></div>
    ${channel.map(x=>`<div>${E(labels[x.kind]||x.kind)}: ${x.kind==='website'&&safeURL(x.value)?`<a href="${E(x.value)}" target="_blank" rel="noopener noreferrer">${E(new URL(x.value,location.href).hostname)}</a>`:E(x.value)} · <small>${E(x.state||'')} ${safeURL(x.url)?`<a href="${E(x.url)}" target="_blank" rel="noopener noreferrer">Джерело</a>`:''}</small>
      ${x.kind==='website'?'':`<button data-copy="${E(x.value)}" type="button">Копіювати</button>`}</div>`).join('')||'<p class="muted">Публічний телефон і пошту не підтверджено.</p>'}
    ${party.code?`<div class="contact-links"><a href="https://youcontrol.com.ua/catalog/company_details/${encodeURIComponent(party.code)}/" target="_blank" rel="noopener noreferrer">Досьє YouControl ↗</a>
      <a href="${E(webContactSearch('"'+party.code+'" '+(party.name||'').slice(0,100)+' офіційний сайт контакти'))}" target="_blank" rel="noopener noreferrer">Знайти сайт і контакти ↗</a>
      ${me.role==='admin'&&!me.demo?`<div><button data-company-crm="${E(party.code)}" type="button" hidden>Звірити в Bitrix</button><div data-crm-result role="status"></div></div>`:''}</div>`:''}
    ${party.id&&me.role==='admin'&&!me.demo?`<details class="admin-tools"><summary>Додати перевірений робочий контакт</summary>
     <form data-verify-company="${i}"><div class="grid"><label>Робочий телефон компанії<input name="phone" type="tel" autocomplete="off"></label><label>Робоча пошта<input name="email" type="email" autocomplete="off"></label><label>Сайт компанії<input name="website" type="url" autocomplete="off"></label><label>Джерело (HTTPS)<input name="url" type="url" required></label></div><details><summary>Додати публічний робочий номер власника</summary><label>Робочий номер власника<input name="owner_phone" type="tel" autocomplete="off"></label><label><input name="public_owner_evidence" type="checkbox"> Джерело прямо вказує, що це номер власника для ділового зв’язку</label></details><button type="submit">Зберегти контакт</button></form></details>`:''}
   </article>`;
 }).join('');
 const address=(o.address||'').split(',').map(s=>s.trim()).filter(Boolean);
 const place=(address.length>2?address.slice(-2).join(', '):o.address||o.title||'').slice(0,150).trim();
 const tenderQuery=place?webContactSearch('site:prozorro.gov.ua/tender "'+place+'" '+(o.locality||'')):'';
 const dreamQuery=place?webContactSearch('site:dream.gov.ua "'+place+'" '+(o.locality||'')):'';
 const evidencePanel=!me.demo?`<details class="admin-tools" data-evidence><summary>Договори й технічні вимоги</summary>
  <p>Звіряємо, чи закупівля стосується саме цього об’єкта і чи в матеріалах згадано ворота або обладнання.</p>
  ${place?`<div class="contact-links"><a href="${E(tenderQuery)}" target="_blank" rel="noopener noreferrer">Знайти в Prozorro ↗</a><a href="${E(dreamQuery)}" target="_blank" rel="noopener noreferrer">Знайти в DREAM ↗</a></div>`:''}
  <button type="button" data-known-evidence hidden>Перевірити знайдені джерела</button>
  <form><label>Публічне посилання Prozorro або DREAM<input name="url" type="url" required placeholder="https://…"></label><button type="submit">Звірити документ</button></form>
  <p data-evidence-status role="status"></p><div data-evidence-output></div></details>`:'';
 host.innerHTML=`${renderContactPriority(o)}${!me.demo?`<div class="note" data-lookup><button type="button" class="primary" disabled>Знайти, до кого звернутися</button><p role="status">Перевіряємо доступні джерела…</p><div data-municipal></div>
  ${place?`<details><summary>Додаткові джерела по об’єкту</summary><div class="contact-links"><a href="${E(webContactSearch('site:gov.ua "'+place+'" містобудівні умови'))}" target="_blank" rel="noopener noreferrer">Містобудівні умови ↗</a><a href="${E(webContactSearch('site:gov.ua "'+place+'" оцінка впливу на довкілля'))}" target="_blank" rel="noopener noreferrer">Матеріали ОВД ↗</a></div></details>`:''}</div>`:''}${evidencePanel}<h2>Компанії, пов’язані з об’єктом</h2>${cards||'<p class="muted">Підтверджених компаній поки немає.</p>'}
 <details class="admin-tools"><summary>Перевірити учасників у документах ЄДЕССБ</summary>${o.documents.filter(d=>d.source==='edessb').map(d=>`<div class="note">${E(d.number||d.official_id)} ${permitTools(d)}</div>`).join('')||'<p>Немає документів ЄДЕССБ.</p>'}</details>`;
 host.querySelectorAll('[data-copy]').forEach(b=>b.onclick=()=>navigator.clipboard.writeText(b.dataset.copy));
 host.querySelectorAll('[data-verify-company]').forEach(form=>form.onsubmit=async ev=>{
  ev.preventDefault();const p=o.companies[Number(form.dataset.verifyCompany)],v=Object.fromEntries(new FormData(form));
  if(!v.phone.trim()&&!v.email.trim()&&!v.website.trim()&&!v.owner_phone.trim())return showError(Error('Вкажіть хоча б один робочий контакт.'));
  v.public_owner_evidence=v.public_owner_evidence==='on';
  const button=form.querySelector('button');button.disabled=true;
  try{
   await api('admin/contact-check',{company_id:p.id,legal_name:p.name,state:'Підтверджено',...v});
   const fresh=await api('object/'+o.id);if(host.isConnected&&detail?.id===o.id){detail=fresh;renderDetail()}
  }catch(e){showError(e)}finally{button.disabled=false}
 });
 if(!me.demo){bindObjectContactSearch(host,o);bindContactEvidence(host,o)}
 bindPermits(o);
}
function renderDocumentHistory(host,o){
 const readable=v=>typeof v==='string'&&!/^ЄДЕССБ\s*·\s*(тип|код)\s*\d+$/iu.test(v.trim())?v.trim():'';
 const date=v=>typeof v==='string'?v.slice(0,10).replace(/^(\d{4})-(\d{2})-(\d{2})$/,'$3.$2.$1'):'';
 const field=(label,value)=>value?kv(label,value):'';
 const link=v=>{const url=safeURL(v);return url?`<a href="${E(url)}" target="_blank" rel="noopener noreferrer">Перейти до джерела</a>`:''};
 const documents=o.documents.map(d=>`<article class="note"><strong>${E(d.number||d.official_id||'Документ')}</strong><div class="grid">${field('Дата реєстрації',date(d.issued))}${field('Дата зміни',d.modified!==d.issued?date(d.modified):'')}${field('Тип документа',readable(d.type))}${field('Статус документа',readable(d.state))}</div>${link(d.url)}${permitTools(d)}</article>`).join('');
 const history=o.versions.map(v=>{
  let doc={};try{doc=JSON.parse(v.payload)||{}}catch{}
  const parties=Array.isArray(doc.participants)?doc.participants.filter(p=>p&&readable(p.name)&&readable(p.role)):[];
  const updated=date(v.modified)||date(doc.modified);
  return `<details class="note"><summary>${E(v.number||'Документ')}${updated?' · '+E(updated):''}</summary><div class="grid">${field('Об’єкт',readable(doc.title))}${field('Адреса',readable(doc.address))}${field('Тип документа',readable(doc.type))}${field('Статус документа',readable(doc.state))}${field('Дата реєстрації',date(doc.issued))}</div>${parties.length?`<h3>Учасники за цією версією</h3><ul>${parties.map(p=>`<li><strong>${E(p.role)}</strong>: ${E(p.name)}${/^[0-9]{8}$/.test(p.code||'')?' · ЄДРПОУ '+E(p.code):''}</li>`).join('')}</ul>`:''}${link(doc.url)}</details>`;
 }).join('');
 host.innerHTML=`<h2>Документи (${o.documents.length})</h2>${o.related_cards?.length>1?'<p class="muted">Одна забудова, кілька документів реєстру.</p>':''}${documents||'<p class="muted">Документів немає.</p>'}${history?'<h2>Історія документів</h2>'+history:''}`;bindPermits(o);
}
function renderDetail(){
 if(!detail)return;
 disposePicker?.();disposePicker=null;
 const panel=objectDialog(),offset=panel.scrollTop,active=panel.contains(document.activeElement)?document.activeElement:null;
 delete panel.dataset.unsaved;
 let o=detail;panel.innerHTML=`<div class="card"><button id="objectClose" type="button" autofocus>← До об’єктів</button><div class="toolbar"><div style="flex:1"><div class="meta">${badgeStatus(o.status)} ${E(o.manual_category||o.category||'Невідомий тип')}</div><h1 id="objectHeading">${E(o.title||'Без назви')}</h1><p class="muted">${E(o.address||'Немає адреси')}</p></div>${!o.owner&&!o.archived?'<button class="primary" id="take">Взяти в роботу</button>':''}<button id="priority" aria-pressed="${!!o.priority}">${o.priority?'★ Пріоритетний':'☆ У пріоритет'}</button><button id="comment">Додати коментар</button>${!me.demo?'<button id="bulkOne" type="button">У пакетний пошук</button><button id="crm-export" type="button">Чернетка Bitrix24</button>':''}${o.owner&&(o.owner===me.id||me.role!=='manager')?'<button id="release">Зняти відповідального</button>':''}</div><div class="panel section grid">${kv('Фактична стадія',o.stage)}${(!o.stage_date||Date.parse(me.today)-Date.parse(o.stage_date)>30*86400000)?'<div class="notice">Потребує перевірки стадії</div>':''}${kv('Відповідальний',o.owner_name)}${kv('Джерело перевірено',o.checked?.slice(0,10))}${kv('Наступна дія',o.next_action)}${kv('Учасники',o.companies.map(c=>c.name+' · '+c.role).join('; '))}${kv('Остання примітка',o.notes[0]?.text)}</div><div class="tabs">${['Огляд','Документи й зміни','Компанії й контакти','Опрацювання',...(!me.demo?['Фото']:[])].map(t=>`<button data-tab="${t}" class="${tab===t?'active':''}">${t}</button>`).join('')}</div><p id="objectError" role="alert"></p><div class="panel section" id="tabbody"></div></div>`;bind('objectClose',closeObject);bind('take',()=>change('take'));bind('release',()=>{if(confirm('Зняти відповідального? Статус і заплановані дії залишаться.'))return change('release')});bind('priority',()=>change('priority',{priority:!o.priority}));bind('crm-export',()=>openCRMExport(o));const selectOne=el('bulkOne');
 if(selectOne){
  const isPicked=()=>bulk.ids.has(Number(o.id));
  const showPicked=()=>{selectOne.textContent=isPicked()?'Прибрати з пакетного пошуку':'У пакетний пошук';selectOne.setAttribute('aria-pressed',String(isPicked()))};
  showPicked();bind('bulkOne',()=>{const id=Number(o.id);if(isPicked())bulk.ids.delete(id);else{
   if(bulk.ids.size>=12)throw Error('У пакетному пошуку вже 12 об’єктів.');
   bulk.mode=true;bulk.ids.add(id)
  }syncBulkContacts();showPicked()});
 }bind('comment',()=>{tab='Опрацювання';renderDetail();el('noteform').querySelector('textarea').focus()});panel.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>{tab=b.dataset.tab;renderDetail()});let t=el('tabbody');addTeamCardStatus();requestAnimationFrame(()=>{if(panel.open&&t.isConnected){panel.scrollTop=offset;if(active?.dataset.tab)panel.querySelector('[data-tab].active')?.focus({preventScroll:true})}});if(tab==='Фото'){renderPhotos(t,o.id);return}if(tab==='Огляд'){t.innerHTML=`<h2>Розташування об’єкта</h2><form id="pointform"><div id="pickmap"></div><div class="grid"><label>Широта<input name="lat" type="number" step="any" required value="${E(o.manual_lat??o.lat??'')}"></label><label>Довгота<input name="lon" type="number" step="any" required value="${E(o.manual_lon??o.lon??'')}"></label></div><label>Причина<input name="reason" required></label><button>Підтвердити точку</button></form><div class="grid">${kv('Регіон',o.region)}${kv('Вид робіт',o.work_type)}${kv('Клас наслідків',o.consequence)}${kv('Додано в базу',o.created?.slice(0,10))}${kv('Остання зміна',o.changed?.slice(0,10))}${kv('Фактичний старт',o.start_date)}${kv('Спостереження',o.stage_date)}${kv('Підтвердження стадії',o.stage_note)}${kv('Офіційна категорія',o.category)}${kv('Ручна категорія',o.manual_category)}${kv('Координати джерела',o.lat!=null?`${o.lat}, ${o.lon}`:null)}${kv('Ручна точка',o.manual_lat!=null?`${o.manual_lat}, ${o.manual_lon}`:null)}</div><h2>Уточнити тип об’єкта</h2><form id="categoryform"><label>Тип<select name="category">${options(opts.category,o.manual_category||o.category)}</select></label><label>Причина<input name="reason" required></label><button>Зберегти уточнення</button></form><h2>Уточнити фактичну стадію</h2><form id="stageform"><label>Стадія<select name="stage">${options(stages,o.stage)}</select></label><label>Дата спостереження<input type="date" name="date" value="${E(me.today)}" required></label><label>Дата старту (якщо відома)<input type="date" name="start_date" value="${E(o.start_date||'')}"></label><label>Джерело або нотатка<textarea name="note" required></textarea></label><button>Зберегти стадію</button></form>`;form('categoryform',b=>change('category',b));form('stageform',b=>change('stage',b));form('pointform',b=>change('point',b));renderPicker(o)}else if(tab==='Документи й зміни'){renderDocumentHistory(t,o)}else if(tab==='Компанії й контакти'){renderContacts(t,o)}else{t.innerHTML=`<h2>Робочий статус</h2><form id="statusform"><label>Статус<select name="status">${options(statuses,o.status)}</select></label><label>Причина / результат<input name="reason" value="${E(o.reason||'')}"></label><label>Наступна перевірка<input name="next_action" type="date" value="${E(o.next_action||'')}"></label><button class="primary">Зберегти статус</button></form>${me.role!=='manager'?`<h2>Відповідальний</h2><form id="assign"><select name="owner"><option value="">Не призначено</option>${opts.users.map(u=>`<option value="${u.id}" ${u.id===o.owner?'selected':''}>${E(u.name)}</option>`).join('')}</select><button>Перепризначити</button></form>`:''}<h2>Примітки</h2><form id="noteform"><textarea name="text" placeholder="Що дізналися про об’єкт?" required></textarea><button>Додати примітку</button></form>${o.notes.map(n=>`<div class="note"><small>${E(n.author_name)} · ${E(n.created.slice(0,16).replace('T',' '))} UTC</small><div>${E(n.text)}</div>${(me.id===n.author||me.role!=='manager')?`<button data-editnote="${n.id}">Редагувати</button>`:''}${o.note_versions.filter(v=>v.note_id===n.id).map(v=>`<details><summary>Редакція · ${E(v.at.slice(0,16))}</summary>${E(v.old_text)}</details>`).join('')}</div>`).join('')}<h2>Наступні дії</h2><form id="schedule"><label>Дата<input name="due" type="date" required value="${E(o.next_action||me.today)}"></label><button>Запланувати</button></form>${o.actions.map(a=>`<div class="note">${E(a.due)} · ${a.closed?E(a.result):'Відкрита дія'} ${!a.closed?`<button data-close="${a.id}">Закрити</button> <button data-reschedule="${a.id}">Перенести</button>`:''}</div>`).join('')}<h2>Теги</h2><form id="tagsform"><input name="tags" value="${E(o.tags||'')}" placeholder="Теги через кому"><button>Зберегти теги</button></form><h2>Архів</h2><button id="archive">${o.archived?'Повернути з архіву':'Архівувати'}</button>`;form('tagsform',b=>change('tags',b));t.querySelectorAll('[data-editnote]').forEach(b=>b.onclick=async()=>{let n=o.notes.find(x=>x.id===Number(b.dataset.editnote)),text=prompt('Редагувати примітку',n.text);if(text)try{await change('edit_note',{note_id:n.id,text})}catch(e){showError(e)}});t.querySelectorAll('[data-reschedule]').forEach(b=>b.onclick=async()=>{let a=o.actions.find(x=>x.id===Number(b.dataset.reschedule)),due=prompt('Нова дата (РРРР-ММ-ДД)',a.due);if(due)try{await change('reschedule',{action_id:a.id,due})}catch(e){showError(e)}});form('statusform',b=>change('status',b));form('noteform',b=>change('note',b));form('schedule',b=>change('schedule',b));form('assign',b=>change('assign',b));bind('archive',()=>change('archive',{archived:!o.archived}));t.querySelectorAll('[data-close]').forEach(b=>b.onclick=async()=>{let result=prompt('Результат дії');if(result)try{await change('close',{action_id:Number(b.dataset.close),result})}catch(e){showError(e)}})};if(tab==='Компанії й контакти')bindPermits(o)}
async function admin(){if(me?.role!=='admin')return;destroyRoadMap();let [logs,conflicts,sources,quarantine,jobs,merges]=await Promise.all(['logs','conflicts','sources','quarantine','contact-jobs','merges'].map(k=>api('admin/'+k)));root.innerHTML=`<div class="admin"><button id="back">← До об’єктів</button><h1>Адміністрування</h1><p id="error" role="alert"></p><details class="admin-tools panel section" id="team-tools"><summary>Команда й області пілоту</summary><div id="team-body" aria-live="polite"></div></details><details class="admin-tools panel section"><summary>Резервні копії, відновлення й довідка</summary><ol><li><b>Резервна копія:</b> у лаунчері відкрийте меню зі стрілкою та виберіть експорт бази й звітів у ZIP.</li><li><b>Відновлення:</b> лаунчер → стрілка → «Відкрити ZIP резервної копії окремо». Поточна база не замінюється. Інструкція RESTORE.txt є в архіві.</li><li><b>Публічні дані:</b> регулярне завантаження реєстру виконується через «Пошук у ЄДЕССБ». Для зовнішнього набору скористайтесь ручним імпортом нижче.</li></ol></details><details class="admin-tools panel section" id="manual-import"><summary>Ручний імпорт даних</summary><p class="notice">Лише набори документів. ZIP резервної копії застосунку відкривається в лаунчері, не тут.</p><form id="upload"><label>Файл JSON, CSV або ZIP<input type="file" name="file" accept=".json,.csv,.zip" required></label><label>Джерело<input name="source" value="edessb" required></label><label>Період<input name="period" placeholder="Рік / дати"></label><label>Зіставлення полів JSON (необов’язково)<textarea name="mapping" placeholder='{"document_id":"official_document_field","object_id":"official_object_field"}'></textarea></label><button>Попередній перегляд</button></form><div id="preview" aria-live="polite"></div></details><details class="admin-tools panel section"><summary>Джерела, перевірки та обслуговування</summary><h2>Журнал імпорту</h2><div class="panel scroll"><table><thead><tr><th>Джерело</th><th>Початок</th><th>Стан</th><th>Результат</th></tr></thead><tbody>${logs.map(l=>`<tr><td>${E(l.source)}</td><td>${E(l.started)}</td><td>${E(l.status)}</td><td>${E(l.stats)}</td></tr>`).join('')}</tbody></table></div><h2>Джерела</h2>${sources.map(s=>`<div class="panel section"><b>${E(s.name)}</b> · ${s.enabled?'Увімкнено':'Вимкнено'}<p>Остання спроба: ${E(s.last_attempt)} · успіх: ${E(s.last_success)}</p><small>${E(s.url)}</small></div>`).join('')||'<p>Джерела ще не налаштовані фоновим процесом.</p>'}<h2>Карантин</h2>${quarantine.map(q=>`<div class="note">Імпорт ${q.import_id} · ${E(q.reason)} · <small>${E(q.record_hash.slice(0,12))}</small></div>`).join('')||'<p>Карантин порожній</p>'}<h2>Потрібна перевірка</h2>${conflicts.map(c=>`<div class="panel section"><b>${E(c.reason)}</b><pre>${E(c.payload)}</pre><button data-obj="${c.object_id}">Картка ${c.object_id}</button> <button data-resolve="${c.id}">Залишити окремо / поточний стан</button></div>`).join('')||'<p>Немає конфліктів</p>'}<h2>Підтверджене злиття об’єктів</h2><div class="panel section"><form id="mergeform"><label>ID дубля<input name="source" type="number" min="1" required></label><label>ID картки, що залишиться<input name="target" type="number" min="1" required></label><button>Порівняти картки</button></form><div id="mergepreview"></div></div>${merges.map(m=>`<div class="note">Злиття ${m.id}: ${m.source_id} → ${m.target_id} · ${E(m.at)} ${m.undone?'Скасовано':`<button data-undo="${m.id}">Скасувати злиття</button>`}</div>`).join('')}<h2>Черга контактів</h2><div class="panel section">${jobs.map(j=>`<div class="note">${E(j.name)} · ${E(j.code)} · ${E(j.status)} <button data-check="${j.company_id}">Результат перевірки</button></div>`).join('')||'<p>Немає запитів</p>'}<div id="contactcheck"></div></div><h2>Довідник типів</h2><div class="panel section"><form id="dictionary"><label>Новий тип<input name="value" required></label><button>Додати</button></form></div></details></div>`;bind('back',navigateList);el('team-tools').addEventListener('toggle',()=>{if(el('team-tools').open&&!el('team-body').dataset.loaded)renderTeam().catch(showError)});root.querySelectorAll('[data-obj]').forEach(b=>b.onclick=()=>openObject(b.dataset.obj));root.querySelectorAll('[data-resolve]').forEach(b=>b.onclick=async()=>{let reason=prompt('Причина рішення');if(reason)try{await api('admin/conflict-resolve',{id:Number(b.dataset.resolve),reason});admin()}catch(e){showError(e)}});root.querySelectorAll('[data-undo]').forEach(b=>b.onclick=async()=>{if(confirm('Скасувати злиття?'))try{await api('admin/merge-undo',{merge_id:Number(b.dataset.undo)});admin()}catch(e){showError(e)}});form('mergeform',async b=>{let p=await api('admin/merge-preview',b);el('mergepreview').innerHTML=`<h3>Порівняння</h3><div class="grid"><div><b>Дубль</b><pre>${E(JSON.stringify(p.source,null,2))}</pre></div><div><b>Основна картка</b><pre>${E(JSON.stringify(p.target,null,2))}</pre></div></div><p>Документів: ${p.documents.length} · приміток: ${p.notes.length} · дій: ${p.actions.length} · записів аудиту: ${p.audit_count}</p><form id="mergecommit">${Object.entries(p.manual_conflicts).map(([k,v])=>`<div><b>${E(k)}</b><pre>${E(JSON.stringify(v,null,2))}</pre><select name="${E(k)}" required><option value="">Оберіть значення</option><option value="source">Із дубля</option><option value="target">З основної картки</option></select></div>`).join('')}<button class="primary">Підтвердити злиття</button></form>`;form('mergecommit',async choices=>{await api('admin/merge',{...b,choices,preview_hash:p.preview_hash});admin()})});root.querySelectorAll('[data-check]').forEach(b=>b.onclick=()=>{el('contactcheck').innerHTML=`<form id="checkform"><h3>Публічний робочий контакт (ручна перевірка)</h3><label>Юридична назва<input name="legal_name"></label><label>URL джерела<input name="url" type="url"></label><label>Стан<select name="state">${options(['Потребує звірки','Підтверджено','Не знайдено'],'Потребує звірки')}</select></label><label>Сайт<input name="website" type="url"></label><label>Телефон компанії<input name="phone"></label><label>Email компанії<input name="email" type="email"></label><button>Зберегти результат</button></form>`;form('checkform',async data=>{await api('admin/contact-check',{...data,company_id:Number(b.dataset.check)});admin()})});form('dictionary',async b=>{await api('admin/dictionary',b);opts=await api('options');admin()});let previewGeneration=0;el('upload').addEventListener('input',()=>{previewGeneration++;el('preview').replaceChildren()});form('upload',async b=>{const generation=++previewGeneration;el('preview').textContent='Перевіряємо файл…';let f=b.file;if(f.size>100*1024*1024)throw Error('Файл завеликий');let buf=await f.arrayBuffer(),u=new Uint8Array(buf),parts=[];for(let i=0;i<u.length;i+=16384)parts.push(String.fromCharCode(...u.subarray(i,i+16384)));let checksum=[...new Uint8Array(await crypto.subtle.digest('SHA-256',buf))].map(x=>x.toString(16).padStart(2,'0')).join('');const draft={file:btoa(parts.join('')),name:f.name,source:b.source.trim(),period:b.period.trim(),mapping:b.mapping?JSON.parse(b.mapping):{},checksum};let r;try{r=await api('admin/preview',draft)}catch(e){if(generation===previewGeneration)el('preview').textContent='Перевірка не пройдена: '+e.message;return}if(generation!==previewGeneration)return;draft.token=r.token;el('preview').innerHTML=`<h3>Попередній перегляд</h3><p>Файл: <b>${E(draft.name)}</b> · Джерело: <b>${E(draft.source)}</b> · Період: <b>${E(draft.period||'не вказано')}</b></p><p>Усього: ${r.total} · Валідні: ${r.valid} · Відхилені: ${r.rejected}</p><pre>${E(JSON.stringify(r.sample,null,2))}</pre><p>${E(r.errors.join('; '))}</p><button class="primary" id="commit" ${r.valid===0?'disabled':''}>Підтвердити імпорт</button>`;bind('commit',async ev=>{if(generation!==previewGeneration)return;const button=ev.currentTarget;button.disabled=true;try{await api('admin/import',draft);await admin()}finally{button.disabled=false}})})}
async function renderTeam(){
 const panel=el('team-body');if(!panel||me.role!=='admin')return;
 const t=await api('admin/team');if(!panel.isConnected)return;
 const regions=opts.registryRegions||[];
 const managers=t.users.filter(u=>u.role==='manager');
 panel.innerHTML=`<p>Менеджерів: ${managers.filter(u=>!u.disabled).length} активних / ${E(t.manager_limit)}. Області пілоту визначають швидкий фільтр, а не права доступу.</p>
 <form id="team-regions"><fieldset><legend>Оберіть три області</legend><div class="chips">${regions.map(r=>`<label><input type="checkbox" name="region" value="${E(r)}" ${t.regions.includes(r)?'checked':''}> ${E(r)}</label>`).join('')}</div></fieldset><button>Зберегти області</button></form>
 <h3>Менеджери</h3>${managers.map(u=>`<div class="note"><b>${E(u.name)}</b> · ${u.disabled?'Вимкнено':'Активний'} <button type="button" data-team-reset="${E(u.id)}">Змінити пароль</button> <button type="button" data-team-toggle="${E(u.id)}" data-disabled="${u.disabled?'1':'0'}">${u.disabled?'Увімкнути':'Вимкнути'}</button></div>`).join('')||'<p>Менеджерів поки немає.</p>'}
 <div id="team-reset"></div><h3>Новий менеджер</h3><form id="team-create"><label>Ім’я користувача<input name="name" autocomplete="off" required></label><label>Пароль<input name="password" type="password" autocomplete="new-password" required></label><button>Створити менеджера</button></form><p id="team-result" role="status"></p>`;
 panel.dataset.loaded='1';
 async function update(data,button){button.disabled=true;try{await api('admin/team',data);await renderTeam();el('team-result').textContent='Зміни збережено.'}catch(e){el('team-result').textContent=e.message}finally{button.disabled=false}}
 const bindTeam=(id,build)=>el(id).addEventListener('submit',e=>{e.preventDefault();try{const f=new FormData(e.currentTarget),data=build(f);update(data,e.currentTarget.querySelector('button'))}catch(err){el('team-result').textContent=err.message}});
 bindTeam('team-regions',f=>{const selected=f.getAll('region');if(selected.length!==3)throw Error('Оберіть рівно три області.');return {action:'regions',regions:selected}});
 bindTeam('team-create',f=>({action:'create',name:f.get('name').trim(),password:f.get('password')}));
 panel.querySelectorAll('[data-team-toggle]').forEach(b=>b.onclick=()=>{const enable=b.dataset.disabled==='1';if(enable||confirm('Вимкнути доступ цього менеджера?'))update({action:enable?'enable':'disable',id:Number(b.dataset.teamToggle)},b)});
 panel.querySelectorAll('[data-team-reset]').forEach(b=>b.onclick=()=>{const id=Number(b.dataset.teamReset);el('team-reset').innerHTML='<form id="team-password"><label>Новий пароль<input name="password" type="password" autocomplete="new-password" required></label><button>Зберегти новий пароль</button></form>';bindTeam('team-password',f=>({action:'reset',id,password:f.get('password')}));el('team-password').querySelector('input').focus()});
}
async function openCRMExport(o){
 const path='crm/object/'+encodeURIComponent(o.id);
 const [settings,existing]=await Promise.all([api('crm/settings'),api(path)]);
 if(detail?.id!==o.id)return;
 const dialog=document.createElement('dialog');
 dialog.className='admin-tools';
 dialog.setAttribute('aria-labelledby','crm-draft-title');
 dialog.style.cssText='width:min(46rem,calc(100% - 1.5rem));max-height:90dvh;overflow:auto';
 const mode=settings.mode;
 dialog.innerHTML=`<div class="toolbar"><h2 id="crm-draft-title">Чернетка передачі у Bitrix24</h2><button id="crm-close" type="button">Закрити</button></div>
 <p class="notice">${mode==='test'?'Тестовий режим. Реальні записи Bitrix24 не змінюються.':mode==='live'?(settings.write_enabled===true?'Зміни у Bitrix24 лише після окремого підтвердження.':'Лише перегляд. Запис у Bitrix24 вимкнено.'):'Інтеграція вимкнена.'}</p>
 <p><b>${E(o.title)}</b> · ${E(o.address)}<br>Відповідальний у Strider: ${E(o.owner_name||'Не призначено')}</p>
 <div id="crm-form-slot"></div><div id="crm-receipt" aria-live="polite"></div><p id="crm-status" role="status"></p>`;
 root.append(dialog);
 dialog.addEventListener('close',()=>dialog.remove(),{once:true});
 dialog.querySelector('#crm-close').onclick=()=>dialog.close();
 dialog.showModal();
 if(!['test','live'].includes(mode))return;
 const mayWrite=mode==='test'||settings.write_enabled===true;
 const q=x=>dialog.querySelector(x), status=q('#crm-status'), stage=q('#crm-receipt');
 let generation=0,busy=false;
 async function guarded(button,fn){
  if(busy)return;
  busy=true;button.disabled=true;status.textContent='Зачекайте…';
  try{await fn();status.textContent=''}catch(e){status.textContent=e.message}finally{button.disabled=false;busy=false}
 }
 function receipt(r){
  const v=r.receipt||r;
  const leadLink=v.url&&safeURL(v.url);
  const photoState={none:'Не вибрано',pending:'Очікують передачі',done:'Передано'}[v.photos]||'Невідомо';
  stage.innerHTML=`<section class="panel section"><h3>Квитанція передачі</h3>
    <p>Стан: <b>${E(({creating:'Створення ще не підтверджено',attached:'Передано',linked:'Прив’язано',uncertain:'Потрібна звірка',attaching:'Триває завантаження',attachment_uncertain:'Потрібна звірка фото'})[v.state]||v.state||'Невідомо')}</b>${v.lead_id?' · ID Bitrix24: '+E(v.lead_id):''}</p>
    ${leadLink?'<p><a target="_blank" rel="noopener noreferrer" href="'+E(leadLink)+'">Відкрити картку Bitrix24</a></p>':''}
    ${v.message?'<p>'+E(v.message)+'</p>':''}
    <p>Фото: ${E(photoState)}</p>
    ${(mayWrite&&v.photos==='pending'&&v.lead_id)?'<button id="crm-retry" type="button">Повторити лише фото</button>':''}
    ${['creating','uncertain'].includes(v.state)?'<button id="crm-reconcile" type="button">Звірити стан у Bitrix24</button>':''}
   </section>`;
  const retry=q('#crm-retry');
  if(retry)retry.onclick=()=>{if(mode==='live'&&!confirm('Повторно передати в Bitrix24 лише фото, які ще не передано?'))return;return guarded(retry,async()=>receipt(await api(path,{action:'retry_photos',...(mode==='live'?{confirm_live:true}:{})})))};
  const reconcile=q('#crm-reconcile');
  if(reconcile)reconcile.onclick=()=>guarded(reconcile,async()=>receipt(await api(path,{action:'reconcile'})));
 }
 if(existing.receipt){
  receipt(existing.receipt);
  return;
 }
 let photos=[];
 try{photos=(await api('object-photos/'+encodeURIComponent(o.id))).items||[]}catch(e){status.textContent='Фото недоступні: '+e.message}
 if(!dialog.isConnected)return;
 q('#crm-form-slot').innerHTML=`<form id="crm-draft">
  <label>Ім’я контакту<input name="name" autocomplete="off" required maxlength="160"></label>
  <label>Телефон, перевірений вручну<input name="phone" type="tel" required maxlength="50"></label>
  <label>Email (необов’язково)<input name="email" type="email" maxlength="254"></label>
  <label>Компанія (необов’язково)<input name="company" maxlength="200"></label>
  <label>Нотатка для Bitrix24<textarea name="note" maxlength="2000"></textarea></label>
  <fieldset><legend>Фото для передачі</legend>${photos.length?photos.map((p,i)=>`<label><input name="photo_id" type="checkbox" value="${E(p.id)}"> Фото ${i+1} · ${E(p.created?.slice(0,10))}</label>`).join(''):'<span class="muted">Доступних фото немає.</span>'}</fieldset>
  <label><input type="checkbox" name="approved" required> Я вручну перевірив контакт і вибрані дані</label>
  <button type="submit">Попередній перегляд</button>
 </form>`;
 const form=q('#crm-draft');
 form.oninput=()=>{generation++;stage.replaceChildren()};
 form.onsubmit=e=>{
  e.preventDefault();if(busy)return;
  const f=new FormData(form), version=++generation;
  const contact=Object.fromEntries(['name','phone','email','company'].map(k=>[k,String(f.get(k)||'').trim()]).filter(([,v])=>v));
  if(!contact.name||!contact.phone){status.textContent='Вкажіть ім’я та перевірений телефон.';return}
  stage.replaceChildren();
  guarded(form.querySelector('button'),async()=>{
   const data=await api(path,{action:'preview',contact,note:String(f.get('note')||'').trim(),photo_ids:f.getAll('photo_id'),approved:f.has('approved')});
   if(version!==generation||!dialog.isConnected)return;
   const p=data, fields=p.fields||{}, candidates=Array.isArray(p.candidates)?p.candidates:[];
   if(!(data.token||p.token))throw Error('Попередній перегляд не підтверджено сервером.');
   stage.innerHTML=`<form id="crm-decision" class="panel section"><h3>Що буде передано</h3>
   <p><b>${E(fields.title||fields.object_title||o.title)}</b> · ${E(fields.address||o.address)}</p>
   <p><b>${E(fields.name||contact.name)}</b> · ${E(fields.phone||contact.phone)}${fields.email?' · '+E(fields.email):''}${fields.company?' · '+E(fields.company):''}</p>
   ${f.get('note')?'<p>Нотатка: '+E(f.get('note'))+'</p>':''}
   <p>Фото: ${E(p.photo_count??f.getAll('photo_id').length)}. Відповідальний у CRM: ${E(fields.responsible||'Не призначено')}.</p>
   ${['CONTACT','COMPANY'].map(type=>p.matches?.[type]?.length?'<p class="notice">'+(type==='CONTACT'?'Збіг за контактом':'Збіг за компанією')+': ID '+E(p.matches[type].join(', '))+'. Це не доказ, що забудова вже є в CRM.</p>':'').join('')}
   <fieldset><legend>Дія з карткою Bitrix24</legend>
   ${candidates.map(c=>`<label><input type="radio" name="decision" value="link:${E(c.id??c.remote_id)}" required> Прив’язати до ${E(c.title||c.name||'картки')} · ID ${E(c.id??c.remote_id)}${c.exact?' · точний збіг':''}</label>`).join('')}
   ${p.may_create===true?'<label><input type="radio" name="decision" value="create" required> Створити нову картку</label>':''}
   </fieldset>
   ${mayWrite?'<label><input type="checkbox" required> Підтверджую вибрану дію '+(mode==='test'?'в тестовому режимі':'у Bitrix24')+'</label>':'<p class="notice">Запис вимкнено. Кандидати показані лише для перевірки.</p>'}
   <button type="submit"${!mayWrite||(!candidates.length&&p.may_create!==true)?' disabled':''}>${mode==='test'?'Виконати тестову передачу':'Підтвердити передачу'}</button></form>`;
   const decision=q('#crm-decision');
   decision.onsubmit=ev=>{
    ev.preventDefault();if(busy||!mayWrite||version!==generation||!decision.reportValidity())return;
    const value=new FormData(decision).get('decision');
    if(!value)return;
    const [action,remote_id]=String(value).split(':');
    guarded(decision.querySelector('button'),async()=>{const res=await api(path,{action:'submit',token:data.token||p.token,decision:action,...(mode==='live'?{confirm_live:true}:{}),...(remote_id?{remote_id:Number(remote_id)}:{})});form.remove();receipt(res)});
   };
  });
 };
}

boot();

