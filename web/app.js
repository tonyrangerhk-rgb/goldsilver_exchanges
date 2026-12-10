const U = DATA.meta.unit_factors;
const state = {
  theme: localStorage.getItem('gsx-theme') || 'auto',
  unit: localStorage.getItem('gsx-unit') || 'tonnes',
  lang: (localStorage.getItem('gsx-lang') === 'en' ? 'en' : 'zh')
};

function t(key, vars){
  const pack = (typeof I18N !== 'undefined' && I18N[state.lang]) || {};
  const fallback = (typeof I18N !== 'undefined' && I18N.zh) || {};
  let str = pack[key] != null ? pack[key] : (fallback[key] != null ? fallback[key] : key);
  if(vars){
    Object.keys(vars).forEach(k=>{
      str = String(str).split('{'+k+'}').join(vars[k] == null ? '' : String(vars[k]));
    });
  }
  return str;
}
function applyI18n(){
  document.documentElement.lang = state.lang === 'zh' ? 'zh-HK' : 'en';
  document.title = t('doc_title');
  $all('[data-i18n]').forEach(el=>{ el.textContent = t(el.getAttribute('data-i18n')); });
  $all('[data-i18n-html]').forEach(el=>{ el.innerHTML = t(el.getAttribute('data-i18n-html')); });
  $all('[data-i18n-aria]').forEach(el=>{ el.setAttribute('aria-label', t(el.getAttribute('data-i18n-aria'))); });
  $all('[data-lang-btn]').forEach(b=>b.setAttribute('aria-pressed', b.dataset.langBtn===state.lang?'true':'false'));
  const compiled = $('#compiled-line');
  if(compiled){
    const stamp = DATA.meta.as_of_hkt || DATA.meta.compiled_at_hkt || '';
    compiled.textContent = stamp ? t('as_of_compiled', {date: stamp}) : '';
  }
}
function applyLang(){
  localStorage.setItem('gsx-lang', state.lang);
  applyI18n();
  renderSources();
  renderAll();
}
function dateLocale(){ return state.lang==='zh' ? 'zh-HK' : 'en-GB'; }
function gapText(g){
  const pack = (typeof I18N !== 'undefined' && I18N[state.lang] && I18N[state.lang].gaps) || {};
  const fb = (typeof I18N !== 'undefined' && I18N.zh && I18N.zh.gaps) || {};
  const hit = pack[g.topic] || fb[g.topic];
  if(hit) return {topic: hit.topic, detail: hit.detail};
  return {topic: g.topic_zh && state.lang==='zh' ? g.topic_zh : g.topic,
          detail: g.detail_zh && state.lang==='zh' ? g.detail_zh : g.detail};
}


function $(sel, el=document){ return el.querySelector(sel); }
function $all(sel, el=document){ return [...el.querySelectorAll(sel)]; }

function applyTheme(){
  if(state.theme==='auto') document.documentElement.removeAttribute('data-theme');
  else document.documentElement.setAttribute('data-theme', state.theme);
  $all('[data-theme-btn]').forEach(b=>b.setAttribute('aria-pressed', b.dataset.themeBtn===state.theme?'true':'false'));
}
function applyUnit(){
  localStorage.setItem('gsx-unit', state.unit);
  $all('[data-unit-btn]').forEach(b=>b.setAttribute('aria-pressed', b.dataset.unitBtn===state.unit?'true':'false'));
  renderAll();
}

function parseD(s){
  if(!s) return NaN;
  if(s.length===7) s += '-01';
  return Date.parse(s + 'T00:00:00Z');
}
function fmtD(s){
  if(!s) return '—';
  if(/^\d{4}-\d{2}$/.test(s)){
    const [y,m]=s.split('-');
    return new Date(Date.UTC(+y,+m-1,1)).toLocaleDateString(dateLocale(),{month:'short',year:'numeric',timeZone:'UTC'});
  }
  const d=new Date(s+'T00:00:00Z');
  return d.toLocaleDateString(dateLocale(),{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'});
}
function fmtN(n, dec=2){
  if(n==null || Number.isNaN(n)) return '—';
  const abs=Math.abs(n);
  const d = dec!=null ? dec : (abs>=1000?0:abs>=100?1:abs>=10?2:3);
  return n.toLocaleString('en-US',{maximumFractionDigits:d,minimumFractionDigits:0});
}
function fmtUSD(n, dec=2){
  if(n==null) return '—';
  return '$'+n.toLocaleString('en-US',{minimumFractionDigits:dec,maximumFractionDigits:dec});
}
function fromToz(toz, unit){
  if(toz==null) return null;
  if(unit==='toz') return toz;
  if(unit==='kg') return toz / U.toz_per_kg;
  return toz / U.toz_per_tonne;
}
function fromKg(kg, unit){
  if(kg==null) return null;
  if(unit==='kg') return kg;
  if(unit==='toz') return kg * U.toz_per_kg;
  return kg / 1000;
}
function unitLabel(unit){
  return t('unit.'+unit);
}
function fmtQty(val, unit, {from='toz'}={}){
  const n = from==='toz' ? fromToz(val, unit) : fromKg(val, unit);
  if(n==null) return '—';
  if(unit==='toz'){
    if(Math.abs(n)>=1e6) return fmtN(n/1e6, 2)+' '+t('suffix_moz');
    if(Math.abs(n)>=1e3) return fmtN(n/1e3, 1)+' '+t('suffix_koz');
    return fmtN(n,0)+' '+t('suffix_oz');
  }
  if(unit==='kg'){
    if(Math.abs(n)>=1e6) return fmtN(n/1e6, 2)+' '+t('suffix_kt');
    return fmtN(n, 0)+' '+t('suffix_kg');
  }
  if(Math.abs(n)>=1000) return fmtN(n, 0)+' '+t('suffix_t');
  if(Math.abs(n)>=100) return fmtN(n, 1)+' '+t('suffix_t');
  return fmtN(n, 2)+' '+t('suffix_t');
}
function yTicks(min,max,n=5){
  if(min===max){ min=min-1; max=max+1; }
  const span=max-min;
  const raw=span/n;
  const mag=Math.pow(10, Math.floor(Math.log10(raw)));
  const step=[1,2,2.5,5,10].map(x=>x*mag).find(x=>x>=raw) || mag*10;
  const lo=Math.floor(min/step)*step;
  const hi=Math.ceil(max/step)*step;
  const ticks=[];
  for(let v=lo; v<=hi+step/2; v+=step) ticks.push(+v.toFixed(10));
  return {lo,hi,ticks,step};
}
function cssVar(name){ return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }

function attachTip(host){
  let tip=$('.tip', host);
  if(!tip){ tip=document.createElement('div'); tip.className='tip'; host.appendChild(tip); }
  return tip;
}


/* ---------- single source of truth for series styling ----------
   Every line / bar colour, dash style and label comes from here.
   Legends are generated from the series a chart actually draws, so a
   legend swatch, plotted line and tooltip dot can never disagree. */
const SERIES = {
  lbma_pm:{c:'--gold'}, gcf:{c:'--comex',dash:1}, sif80:{c:'--silver'}, sge:{c:'--sge-au',dash:1},
  ratio_comex:{c:'--gold'}, ratio_clear:{c:'--comex',dash:1},
  gold_l:{c:'--gold'}, silver_r:{c:'--silver'}, shfe_au:{c:'--gold'}, shfe_ag:{c:'--silver'},
  registered:{c:'--comex'}, eligible:{c:'--muted'}, pledged:{c:'--down'}, combined:{c:'--ink',dash:1,w:1.5},
  onwarrant:{c:'--shfe'},
  oi_au:{c:'--gold'}, oi_ag:{c:'--silver'}, clear_au:{c:'--gold'}, clear_ag:{c:'--silver'},
  vol_au:{c:'--comex',l:'fut_h_vol_au'}, vol_ag:{c:'--silver',l:'fut_h_vol_ag'},
  mm_net:{c:'--comex'}, prod_net:{c:'--down'}, swap_net:{c:'--up',dash:1},
  mm_long:{c:'--up'}, mm_short:{c:'--down'}, oi_r:{c:'--muted',dash:1},
  real:{c:'--down'}, dollar:{c:'--hk'}, effr:{c:'--comex'}, dgs10:{c:'--down'},
  be:{c:'--lbma',dash:1}, wti:{c:'--shfe'}, cpi:{c:'--sge'},
  lease_silver:{c:'--silver'}, lease_gold:{c:'--gold'},
  // silver lease (bars, left) + COMEX silver futures (line, right)
  slp_lease:{c:'--comex',bar:1}, slp_price:{c:'--shfe'},
  margin_au:{c:'--gold'}, margin_ag:{c:'--silver'}, margin_usd_au:{c:'--gold'}, margin_usd_ag:{c:'--silver'}
};
function resolveSeries(s){
  const d=SERIES[s.id];
  if(!d) return s;
  return Object.assign({}, s, {
    name: t(d.l || ('leg_'+s.id)),
    color: cssVar(d.c),
    dashed: !!d.dash,
    bar: !!d.bar,
    width: d.w
  });
}
function swatch(color, o={}){
  if(o.bar) return `<svg class="sw" width="12" height="10" viewBox="0 0 12 10" aria-hidden="true"><rect x="0" y="1" width="12" height="8" rx="2" fill="${color}"/></svg>`;
  if(o.small) return `<svg class="sw" width="18" height="8" viewBox="0 0 18 8" aria-hidden="true"><line x1="1" y1="4" x2="17" y2="4" stroke="${color}" stroke-width="${o.width||2.5}" ${o.dashed?'stroke-dasharray="4 3"':''} stroke-linecap="round"/></svg>`;
  return `<svg class="sw" width="24" height="10" viewBox="0 0 24 10" aria-hidden="true"><line x1="1.5" y1="5" x2="22.5" y2="5" stroke="${color}" stroke-width="${o.width||2.5}" ${o.dashed?'stroke-dasharray="5 4"':''} stroke-linecap="round"/></svg>`;
}
function fillLegend(host, items, o={}){
  const el = host && host.id ? document.querySelector('[data-legend-for="'+host.id+'"]') : null;
  if(!el) return;
  el.innerHTML = items.map(s=>`<span class="lg">${swatch(s.color,{dashed:s.dashed,width:s.width,bar:s.bar||o.bar})}<span>${s.name}</span></span>`).join('');
}

function lineChart(host, series, opt={}){
  // series: [{id,data:[[date,value],...], axis:'L'|'R', fmt}] — style comes from SERIES[id]
  series = series.map(resolveSeries);
  const W = host.clientWidth || 640;
  const H = host.clientHeight || 280;
  const m={l: opt.leftPad || 62, r: opt.rightPad || (series.some(s=>s.axis==='R')?62:18), t: 18, b: 32};
  const pw=W-m.l-m.r, ph=H-m.t-m.b;
  const all=[];
  series.forEach(s=>s.data.forEach(p=>{ if(p[1]!=null) all.push(p); }));
  if(!all.length){ host.innerHTML='<p class="note">'+t('no_data')+'</p>'; fillLegend(host,[]); return; }
  let t0=opt.t0, t1=opt.t1;
  const times=all.map(p=>parseD(p[0])).filter(Number.isFinite);
  const dataMin=Math.min(...times), dataMax=Math.max(...times);
  if(t1==null) t1=dataMax;
  if(opt.span!=null) t0 = t1 - opt.span;
  else if(t0==null) t0=dataMin;
  if(t1<t0){ const tmp=t0; t0=t1; t1=tmp; }
  if(t1===t0) t1=t0+86400000;
  const vis=all.filter(p=>{ const tm=parseD(p[0]); return Number.isFinite(tm) && tm>=t0 && tm<=t1; });
  if(!vis.length){ host.innerHTML='<p class="note">'+t('no_data_in_window')+'</p>'; return; }
  const x=t=> m.l + ((t-t0)/(t1-t0))*pw;
  const groups={L:series.filter(s=>s.axis!=='R'), R:series.filter(s=>s.axis==='R')};
  function domain(list){
    const vals=[];
    list.forEach(s=>s.data.forEach(p=>{
      const t=parseD(p[0]);
      if(t>=t0 && t<=t1 && p[1]!=null) vals.push(p[1]);
    }));
    if(!vals.length) return yTicks(0,1);
    let lo=Math.min(...vals), hi=Math.max(...vals);
    if(opt.includeZero){ lo=Math.min(lo,0); hi=Math.max(hi,0); }
    if(opt.zeroMax){
      if(lo>0) lo=0;
      const pad=(hi-lo)*0.06 || Math.abs(hi)*0.06 || 1;
      return yTicks(0, hi+pad, 5);
    }
    const pad=(hi-lo)*0.06 || Math.abs(hi)*0.06 || 1;
    return yTicks(lo-pad, hi+pad, 5);
  }
  const yL=domain(groups.L.length?groups.L:series);
  const yR=groups.R.length?domain(groups.R):null;
  const y= (v, axis)=> {
    const d=axis==='R'&&yR?yR:yL;
    return m.t + ph*(1-(v-d.lo)/(d.hi-d.lo));
  };
  const ink=cssVar('--muted');
  const line=cssVar('--line');
  let g='';
  // grid + left ticks
  yL.ticks.forEach(v=>{
    const yy=y(v,'L');
    g+=`<line x1="${m.l}" x2="${W-m.r}" y1="${yy}" y2="${yy}" stroke="${line}" stroke-width="1"/>`;
    g+=`<text x="${m.l-8}" y="${yy+4}" text-anchor="end" font-size="11" fill="${ink}">${opt.fmtL?opt.fmtL(v):fmtN(v)}</text>`;
  });
  if(yR){
    yR.ticks.forEach(v=>{
      const yy=y(v,'R');
      g+=`<text x="${W-m.r+8}" y="${yy+4}" text-anchor="start" font-size="11" fill="${ink}">${opt.fmtR?opt.fmtR(v):fmtN(v)}</text>`;
    });
  }
  // x ticks ~ 6
  const xt=[];
  const nXt = W<480 ? 2 : W<680 ? 3 : 5;
  for(let i=0;i<=nXt;i++){
    const t=t0+(t1-t0)*i/nXt;
    xt.push(t);
  }
  xt.forEach((t,i)=>{
    const xx=x(t);
    const ds=new Date(t).toISOString().slice(0,10);
    const anc=(i===xt.length-1 && m.r<50)?'end':'middle'; // keep the last date inside the SVG
    g+=`<text x="${xx+(anc==='end'?8:0)}" y="${H-8}" text-anchor="${anc}" font-size="11" fill="${ink}">${fmtD(ds)}</text>`;
  });
  if(opt.yLabelL) g+=`<text x="${m.l}" y="11" text-anchor="start" font-size="10" fill="${ink}">${opt.yLabelL}</text>`;
  if(opt.yLabelR) g+=`<text x="${W-m.r}" y="11" text-anchor="end" font-size="10" fill="${ink}">${opt.yLabelR}</text>`;
  // zero line if in range
  if(yL.lo<0 && yL.hi>0){
    const yy=y(0,'L');
    g+=`<line x1="${m.l}" x2="${W-m.r}" y1="${yy}" y2="${yy}" stroke="${ink}" stroke-width="1" stroke-dasharray="3 3" opacity=".5"/>`;
  }
  const paths=[];
  series.forEach((s,si)=>{
    const pts=s.data.filter(p=>{
      const t=parseD(p[0]); return Number.isFinite(t) && t>=t0 && t<=t1 && p[1]!=null;
    }).map(p=>({t:parseD(p[0]), d:p[0], v:p[1]}));
    if(!pts.length) return;
    let d='';
    pts.forEach((p,i)=>{ d+=(i?'L':'M')+x(p.t).toFixed(1)+','+y(p.v,s.axis).toFixed(1)+' '; });
    const dash=s.dashed?'stroke-dasharray="5 4"':'';
    if(pts.length>1){
      g+=`<path d="${d}" fill="none" stroke="${s.color}" stroke-width="${s.width||2}" ${dash} stroke-linejoin="round" stroke-linecap="round"/>`;
    }
    if(pts.length<=3){
      pts.forEach(p=>{
        g+=`<circle cx="${x(p.t).toFixed(1)}" cy="${y(p.v,s.axis).toFixed(1)}" r="3.2" fill="${s.color}"/>`;
      });
    }
    paths.push({s,pts});
  });
  g+=`<line class="cl" x1="0" x2="0" y1="${m.t}" y2="${m.t+ph}" stroke="${ink}" stroke-dasharray="4 3" visibility="hidden"/>`;
  g+=`<rect class="ov" x="${m.l}" y="${m.t}" width="${pw}" height="${ph}" fill="transparent"/>`;
  host.innerHTML=`<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" style="display:block">${g}</svg>`;
  fillLegend(host, series);
  const tip=attachTip(host);
  const cl=host.querySelector('.cl');
  const ov=host.querySelector('.ov');
  ov.addEventListener('pointermove', ev=>{
    const r=host.getBoundingClientRect();
    const px=ev.clientX-r.left;
    const t=t0+((px-m.l)/pw)*(t1-t0);
    // nearest from first series with points, union
    let best=null, bestD=Infinity, bestT=null;
    paths.forEach(P=>{
      P.pts.forEach(p=>{
        const dd=Math.abs(p.t-t);
        if(dd<bestD){ bestD=dd; bestT=p.t; best=p; }
      });
    });
    if(!best) return;
    cl.setAttribute('x1', x(bestT)); cl.setAttribute('x2', x(bestT)); cl.setAttribute('visibility','visible');
    let html=`<strong>${fmtD(best.d)}</strong>`;
    paths.forEach(P=>{
      let q=P.pts[0], bd=Infinity;
      P.pts.forEach(p=>{ const dd=Math.abs(p.t-bestT); if(dd<bd){bd=dd;q=p;} });
      // only show if close in time (3 days)
      if(bd<=3*86400000){
        const fmt=P.s.fmt || opt.fmtTip || (v=>fmtN(v));
        html+=`<div>${swatch(P.s.color,{dashed:P.s.dashed,width:P.s.width,small:true})}<span>${P.s.name}: ${fmt(q.v)}</span></div>`;
      }
    });
    tip.innerHTML=html; tip.style.display='block';
    const tw=tip.offsetWidth, th=tip.offsetHeight;
    let left=x(bestT)+10, top=m.t+8;
    if(left+tw>W-4) left=x(bestT)-tw-10;
    if(left<4) left=4;
    tip.style.left=left+'px'; tip.style.top=top+'px';
  });
  ov.addEventListener('pointerleave', ()=>{ cl.setAttribute('visibility','hidden'); tip.style.display='none'; });
}

/* ---------- dual-axis bars (left) + line (right) ----------
   Used by "COMEX silver futures price vs silver lease rate".
   bars: one series [{id,data:[[date,v]...],fmt}] on the left axis (bars grow from zero);
   line: one series [{id,data,fmt,axis:'R'}] on the right axis. Style comes from SERIES[id]. */
function barLineChart(host, bars, line, opt={}){
  bars = bars.map(resolveSeries);
  line = line.map(s=>resolveSeries(Object.assign({axis:'R'}, s)));
  const series=[...bars, ...line];
  const W = host.clientWidth || 640;
  const H = host.clientHeight || 280;
  const m={l: opt.leftPad || 62, r: line.length ? 62 : 18, t: 18, b: 32};
  const pw=W-m.l-m.r, ph=H-m.t-m.b;
  const all=[];
  series.forEach(s=>s.data.forEach(p=>{ if(p[1]!=null && Number.isFinite(parseD(p[0]))) all.push(p); }));
  if(!all.length){ host.innerHTML='<p class="note">'+t('no_data')+'</p>'; fillLegend(host,[]); return; }
  let t0=opt.t0, t1=opt.t1;
  const times=all.map(p=>parseD(p[0]));
  const dataMin=Math.min(...times), dataMax=Math.max(...times);
  if(t1==null) t1=dataMax;
  if(opt.span!=null) t0 = t1 - opt.span;
  else if(t0==null) t0=dataMin;
  if(t1<t0){ const tmp=t0; t0=t1; t1=tmp; }
  if(t1===t0) t1=t0+86400000;
  const inWin=p=>{ const tm=parseD(p[0]); return Number.isFinite(tm) && tm>=t0 && tm<=t1 && p[1]!=null; };
  if(!all.some(inWin)){ host.innerHTML='<p class="note">'+t('no_data_in_window')+'</p>'; return; }
  // pad the time axis by half a typical bar spacing so the first/last bars are not clipped
  const barTimes=[...new Set([].concat(...bars.map(s=>s.data.filter(inWin).map(p=>parseD(p[0])))))].sort((a,b)=>a-b);
  let step=86400000;
  if(barTimes.length>1){
    const gaps=[]; for(let i=1;i<barTimes.length;i++) gaps.push(barTimes[i]-barTimes[i-1]);
    gaps.sort((a,b)=>a-b); step=gaps[Math.floor(gaps.length/2)] || 86400000;
  }
  const tt0=t0-step/2, tt1=t1+step/2;
  const x=tm=> m.l + ((tm-tt0)/(tt1-tt0))*pw;
  const bw=Math.max(1, Math.min(18, step/(tt1-tt0)*pw*0.72));
  // smallest tick step (<= target ticks) from the nice-number ladder; optionally force a tick on zero
  function niceDomain(lo, hi, target, zeroTick){
    if(lo===hi){ lo-=1; hi+=1; }
    const cands=[];
    for(let e=-3;e<=6;e++) [1,2,2.5,5].forEach(b=>cands.push(+(b*Math.pow(10,e)).toFixed(10)));
    let best=null;
    cands.forEach(step=>{
      const L=Math.floor(lo/step+1e-9)*step, H=Math.ceil(hi/step-1e-9)*step;
      const n=Math.round((H-L)/step)+1;
      if(n>target+1 || n<3) return;
      if(best==null || step<best.step) best={step,lo:+L.toFixed(10),hi:+H.toFixed(10)};
    });
    if(!best){ const r=yTicks(lo,hi,5); best={step:r.step,lo:r.lo,hi:r.hi}; }
    const ticks=[];
    for(let v=best.lo; v<=best.hi+best.step/2; v+=best.step) ticks.push(+v.toFixed(10));
    return {lo:best.lo, hi:best.hi, ticks, step:best.step};
  }
  function domain(list, includeZero, target){
    const vals=[];
    list.forEach(s=>s.data.forEach(p=>{ if(inWin(p)) vals.push(p[1]); }));
    if(!vals.length) return yTicks(0,1);
    let lo=Math.min(...vals), hi=Math.max(...vals);
    if(includeZero){ lo=Math.min(lo,0); hi=Math.max(hi,0); }
    const pad=(hi-lo)*0.06 || Math.abs(hi)*0.06 || 1;
    return niceDomain(lo-pad, hi+pad, target||5);
  }
  const yL=domain(bars.length?bars:series, true, 5);
  const yR=line.length?domain(line, false, 8):null;
  const y=(v,axis)=>{ const d=axis==='R'&&yR?yR:yL; return m.t + ph*(1-(v-d.lo)/(d.hi-d.lo)); };
  const ink=cssVar('--muted');
  const lineC=cssVar('--line');
  let g='';
  yL.ticks.forEach(v=>{
    const yy=y(v,'L');
    g+=`<line x1="${m.l}" x2="${W-m.r}" y1="${yy}" y2="${yy}" stroke="${lineC}" stroke-width="1"/>`;
    g+=`<text x="${m.l-8}" y="${yy+4}" text-anchor="end" font-size="11" fill="${ink}">${opt.fmtL?opt.fmtL(v):fmtN(v)}</text>`;
  });
  if(yR){
    yR.ticks.forEach(v=>{
      const yy=y(v,'R');
      g+=`<text x="${W-m.r+8}" y="${yy+4}" text-anchor="start" font-size="11" fill="${ink}">${opt.fmtR?opt.fmtR(v):fmtN(v)}</text>`;
    });
  }
  const nXt = W<480 ? 2 : W<680 ? 3 : 5;
  for(let i=0;i<=nXt;i++){
    const tm=tt0+(tt1-tt0)*i/nXt;
    const ds=new Date(tm).toISOString().slice(0,10);
    g+=`<text x="${x(tm)}" y="${H-8}" text-anchor="middle" font-size="11" fill="${ink}">${fmtD(ds)}</text>`;
  }
  if(opt.yLabelL) g+=`<text x="${m.l}" y="11" text-anchor="start" font-size="10" fill="${ink}">${opt.yLabelL}</text>`;
  if(opt.yLabelR) g+=`<text x="${W-m.r}" y="11" text-anchor="end" font-size="10" fill="${ink}">${opt.yLabelR}</text>`;
  // bars from the zero baseline
  const y0=y(0,'L');
  bars.forEach(s=>{
    s.data.filter(inWin).forEach(p=>{
      const tm=parseD(p[0]);
      const yv=y(p[1],'L');
      const top=Math.min(y0,yv), h=Math.abs(yv-y0);
      g+=`<rect x="${(x(tm)-bw/2).toFixed(1)}" y="${top.toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(h,0.5).toFixed(1)}" fill="${s.color}" opacity="0.8"/>`;
    });
  });
  if(yL.lo<0 && yL.hi>0){
    g+=`<line x1="${m.l}" x2="${W-m.r}" y1="${y0}" y2="${y0}" stroke="${ink}" stroke-width="1" stroke-dasharray="3 3" opacity=".6"/>`;
  }
  // right-axis line(s)
  const paths=[];
  line.forEach(s=>{
    const ps=s.data.filter(inWin).map(p=>({t:parseD(p[0]), d:p[0], v:p[1]})).sort((a,b)=>a.t-b.t);
    if(!ps.length) return;
    let d='';
    ps.forEach((p,i)=>{ d+=(i?'L':'M')+x(p.t).toFixed(1)+','+y(p.v,'R').toFixed(1)+' '; });
    if(ps.length>1) g+=`<path d="${d}" fill="none" stroke="${s.color}" stroke-width="${s.width||2.2}" stroke-linejoin="round" stroke-linecap="round"/>`;
    else g+=`<circle cx="${x(ps[0].t).toFixed(1)}" cy="${y(ps[0].v,'R').toFixed(1)}" r="3.2" fill="${s.color}"/>`;
    paths.push({s,pts:ps});
  });
  const barPts=[];
  bars.forEach(s=>barPts.push({s, pts:s.data.filter(inWin).map(p=>({t:parseD(p[0]), d:p[0], v:p[1]}))}));
  g+=`<line class="cl" x1="0" x2="0" y1="${m.t}" y2="${m.t+ph}" stroke="${ink}" stroke-dasharray="4 3" visibility="hidden"/>`;
  g+=`<rect class="ov" x="${m.l}" y="${m.t}" width="${pw}" height="${ph}" fill="transparent"/>`;
  host.innerHTML=`<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" style="display:block">${g}</svg>`;
  fillLegend(host, series);
  const tip=attachTip(host);
  const cl=host.querySelector('.cl');
  const ov=host.querySelector('.ov');
  const anchors=[...barPts, ...paths];
  ov.addEventListener('pointermove', ev=>{
    const r=host.getBoundingClientRect();
    const tm=tt0+((ev.clientX-r.left-m.l)/pw)*(tt1-tt0);
    let bestT=null, bestD=Infinity, bestIso=null;
    anchors.forEach(P=>P.pts.forEach(p=>{
      const dd=Math.abs(p.t-tm);
      if(dd<bestD){ bestD=dd; bestT=p.t; bestIso=p.d; }
    }));
    if(bestT==null) return;
    cl.setAttribute('x1', x(bestT)); cl.setAttribute('x2', x(bestT)); cl.setAttribute('visibility','visible');
    let html=`<strong>${fmtD(bestIso)}</strong>`;
    anchors.forEach(P=>{
      let q=null, bd=Infinity;
      P.pts.forEach(p=>{ const dd=Math.abs(p.t-bestT); if(dd<bd){bd=dd;q=p;} });
      if(q && bd<=3*86400000){
        const fmt=P.s.fmt || (v=>fmtN(v));
        html+=`<div>${swatch(P.s.color,{bar:P.s.bar,small:true})}<span>${P.s.name}: ${fmt(q.v)}</span></div>`;
      }
    });
    tip.innerHTML=html; tip.style.display='block';
    const tw=tip.offsetWidth;
    let left=x(bestT)+10;
    if(left+tw>W-4) left=x(bestT)-tw-10;
    if(left<4) left=4;
    tip.style.left=left+'px'; tip.style.top=(m.t+8)+'px';
  });
  ov.addEventListener('pointerleave', ()=>{ cl.setAttribute('visibility','hidden'); tip.style.display='none'; });
}

function stackedBarH(host, rows, opt={}){
  // rows: [{name, parts:[{id,v}]}] — colour/label from SERIES; legend = stacking order
  rows = rows.map(r=>({name:r.name, parts:r.parts.map(p=>{
    const d=SERIES[p.id]||{c:'--muted'};
    return Object.assign({}, p, {color:cssVar(d.c), k:t(d.l||('leg_'+p.id))});
  })}));
  if(rows.length) fillLegend(host, rows[0].parts.map(p=>({name:p.k,color:p.color})), {bar:true});
  const W=host.clientWidth||640;
  const rowH=26, m={l: opt.leftPad||248,r:86,t:8,b:8};
  const H=m.t+m.b+rows.length*rowH;
  const pw=W-m.l-m.r;
  const max=Math.max(1e-9, ...rows.map(r=>r.parts.reduce((s,p)=>s+(p.v||0),0)));
  const ink=cssVar('--muted'); const line=cssVar('--line');
  let g='';
  rows.forEach((r,i)=>{
    const y=m.t+i*rowH;
    let x=m.l;
    const total=r.parts.reduce((s,p)=>s+(p.v||0),0);
    r.parts.forEach(p=>{
      const w=pw*((p.v||0)/max);
      if(w>0) g+=`<rect x="${x}" y="${y+4}" width="${Math.max(w,0)}" height="16" fill="${p.color}" rx="2"/>`;
      x+=w;
    });
    g+=`<text x="${m.l-8}" y="${y+16}" text-anchor="end" font-size="10" fill="${cssVar('--ink')}">${r.name}</text>`;
    g+=`<text x="${W-m.r+8}" y="${y+16}" font-size="11" fill="${ink}">${opt.fmt?opt.fmt(total):fmtN(total)}</text>`;
  });
  host.innerHTML=`<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" style="display:block">${g}</svg>`;
  host.style.height=H+'px';
}

function rangeAfter(isoFrom){
  return Date.parse(isoFrom+'T00:00:00Z');
}

/* ---------- renderers ---------- */
function renderKpis(){
  const k=DATA.kpis, unit=state.unit;
  const inv=DATA.inventories || {};
  const gcf=k.comex_gold_fut_usd, sif=k.comex_silver_fut_usd;
  const yoy=k.cpi_yoy;
  const cpiIdx = DATA.drivers && DATA.drivers.cpi && DATA.drivers.cpi.length ? fmtN(DATA.drivers.cpi[DATA.drivers.cpi.length-1][1],3) : '—';
  const lb=inv.lbma && inv.lbma.latest, sh=inv.shfe && inv.shfe.latest, cg=inv.comex_gold && inv.comex_gold.latest, cs=inv.comex_silver && inv.comex_silver.latest;

  const prices=[
    {k:t('kpi_lbma_pm'), v:fmtUSD(k.lbma_gold_pm_usd?.value,2), s:t('kpi_lbma_pm_s',{date:fmtD(k.lbma_gold_pm_usd?.date)})},
    {k:t('kpi_lbma_am'), v:fmtUSD(k.lbma_gold_am_usd?.value,2), s:t('kpi_lbma_am_s',{date:fmtD(k.lbma_gold_am_usd?.date)})},
    {k:t('kpi_gcf'), v:fmtUSD(gcf?.value,1), s:t('kpi_gcf_s',{name:gcf?.info?.shortName||'Futures', when:gcf?.info?.regularMarketTimeHkt||fmtD(gcf?.date)})},
    {k:t('kpi_sif'), v:fmtUSD(sif?.value,2), s:t('kpi_sif_s',{name:sif?.info?.shortName||'Futures', when:sif?.info?.regularMarketTimeHkt||fmtD(sif?.date)})},
    {k:t('kpi_ratio'), v:fmtN(k.au_ag_ratio_comex?.value,1), s:t('kpi_ratio_s',{date:fmtD(k.au_ag_ratio_comex?.as_of)})},
    {k:t('kpi_sge'), v:k.sge_gold_pm_cny_per_g? fmtN(k.sge_gold_pm_cny_per_g.value,2)+' CNY/g' : '—', s:t('kpi_sge_s',{date:fmtD(k.sge_gold_pm_cny_per_g?.date), usd:fmtUSD(k.sge_gold_pm_usd_per_toz?.value,2)})},
  ];
  const snaps=[
    {k:t('kpi_lbma_au'), v:fmtQty(lb?.gold_toz, unit), s:t('kpi_lbma_au_s',{date:inv.lbma && inv.lbma.as_of})},
    {k:t('kpi_lbma_ag'), v:fmtQty(lb?.silver_toz, unit), s:t('kpi_lbma_ag_s',{date:inv.lbma && inv.lbma.as_of})},
    {k:t('kpi_comex_au'), v:fmtQty(cg?.totals_toz?.combined, unit), s:t('kpi_comex_au_s',{rep:fmtD(inv.comex_gold && inv.comex_gold.as_of_report), act:fmtD(inv.comex_gold && inv.comex_gold.as_of_activity)})},
    {k:t('kpi_comex_ag'), v:fmtQty(cs?.totals_toz?.combined, unit), s:t('kpi_comex_ag_s',{rep:fmtD(inv.comex_silver && inv.comex_silver.as_of_report), act:fmtD(inv.comex_silver && inv.comex_silver.as_of_activity)})},
    {k:t('kpi_shfe_au'), v:fmtQty(sh?.gold_kg, unit, {from:'kg'}), s:t('kpi_shfe_au_s',{date:fmtD(inv.shfe && inv.shfe.as_of)})},
    {k:t('kpi_shfe_ag'), v:fmtQty(sh?.silver_kg, unit, {from:'kg'}), s:t('kpi_shfe_ag_s',{date:fmtD(inv.shfe && inv.shfe.as_of)})},
  ];
  const macros=[
    {k:t('kpi_effr'), v:fmtN(k.effr?.value,2)+'%', s:t('kpi_effr_s',{date:fmtD(k.effr?.date)})},
    {k:t('kpi_real'), v:fmtN(k.real_10y?.value,2)+'%', s:t('kpi_real_s',{date:fmtD(k.real_10y?.date)})},
    {k:t('kpi_nom'), v:fmtN(k.nom_10y?.value,2)+'%', s:t('kpi_nom_s',{date:fmtD(k.nom_10y?.date)})},
    {k:t('kpi_be'), v:fmtN(k.breakeven_10y?.value,2)+'%', s:t('kpi_be_s',{date:fmtD(k.breakeven_10y?.date)})},
    {k:t('kpi_wti'), v:fmtUSD(k.wti?.value,2)+'/bbl', s:t('kpi_wti_s',{date:fmtD(k.wti?.date)})},
    {k:t('kpi_dollar'), v:fmtN(k.broad_dollar?.value,2), s:t('kpi_dollar_s',{date:fmtD(k.broad_dollar?.date)})},
    {k:t('kpi_cpi'), v:fmtN(yoy?.value,2)+'%', s:t('kpi_cpi_s',{date:fmtD(yoy?.date), idx:cpiIdx})},
  ];
  const ls=k.lease_silver, lg=k.lease_gold;
  if(ls||lg){
    const f=v=>v==null?'—':leaseFmt(v);
    if(ls) macros.push({k:t('kpi_lease_silver'), v:f(ls.value), s:t('kpi_lease_silver_s',{date:fmtD(ls.date), pair:leasePair(ls.pair)})});
    if(lg) macros.push({k:t('kpi_lease_gold'), v:f(lg.value), s:t('kpi_lease_gold_s',{date:fmtD(lg.date), pair:leasePair(lg.pair)})});
  }
  const mg=DATA.margins&&DATA.margins.latest;
  if(mg&&mg.gold&&mg.silver){
    macros.push({k:t('kpi_margin_au'), v:fmtN(mg.gold.pct,1)+'%', s:t('kpi_margin_s',{date:fmtD(mg.gold.date)})});
    macros.push({k:t('kpi_margin_ag'), v:fmtN(mg.silver.pct,1)+'%', s:t('kpi_margin_s',{date:fmtD(mg.silver.date)})});
  }

  function tiles(items){
    return items.map(i=>`<div class="kpi"><div class="k">${i.k}</div><div class="v">${i.v}</div><div class="s">${i.s}</div></div>`).join('');
  }
  const el=$('#kpis'), snap=$('#inv-kpis'), macro=$('#macro-kpis');
  if(el) el.innerHTML=tiles(prices);
  if(snap) snap.innerHTML=tiles(snaps);
  if(macro) macro.innerHTML=tiles(macros);

  const compact=[
    {k:t('kpi_compact_au'), v:fmtUSD(k.lbma_gold_pm_usd?.value,2)},
    {k:t('kpi_compact_ag'), v:fmtUSD(sif?.value,2)},
  ];
  if(mg&&mg.gold&&mg.silver){
    compact.push({k:t('kpi_compact_m_au'), v:fmtN(mg.gold.pct,1)+'%'});
    compact.push({k:t('kpi_compact_m_ag'), v:fmtN(mg.silver.pct,1)+'%'});
  }
  const cEl=$('#kpi-compact');
  if(cEl){
    cEl.innerHTML=compact.map(i=>`<span class="c"><span class="c-k">${i.k}</span><span class="c-v">${i.v}</span></span>`).join('');
  }
}

function chipWindow(host){
  const pressed=$('[data-range][aria-pressed="true"]', (host && host.closest ? host.closest('section') : null) || document);
  const key=pressed?pressed.dataset.range:'3y';
  if(key==='all') return {};
  const day = 86400000;
  const spans = {
    '1w': 7*day,
    '1m': 30*day,
    '6m': 182*day,
    '1y': 365*day,
    '3y': 3*365*day,
    '5y': 5*365*day,
    '10y': 10*365*day
  };
  return {span: spans[key] || 3*365*day};
}
function t0FromChip(host){
  // retained for any leftover callers; prefer chipWindow().span
  const w=chipWindow(host);
  if(w.span==null) return null;
  const anchor = DATA.meta.anchor_date || (DATA.prices && DATA.prices.gcf && DATA.prices.gcf.length ? DATA.prices.gcf[DATA.prices.gcf.length-1][0] : '2026-11-24');
  return Date.parse(anchor+'T00:00:00Z') - w.span;
}

function bindRanges(section, redraw){
  $all('[data-range]', section).forEach(b=>{
    b.addEventListener('click',()=>{
      $all('[data-range]', section).forEach(x=>x.setAttribute('aria-pressed', x===b?'true':'false'));
      redraw();
    });
  });
}

function renderInventoryCharts(){
  const unit=state.unit;
  const win=chipWindow($('#inventories'));
  const fmt=v=>fmtQty(v, unit, {from:'toz'}).replace(/ t$| kg$| oz$| Moz$| koz$/,'');
  // Actually axis should show unit-aware numbers without repeating Moz logic inconsistently.
  const fmtAxis=v=>{
    if(unit==='toz'){
      if(Math.abs(v)>=1e6) return (v/1e6).toFixed(1)+'M';
      if(Math.abs(v)>=1e3) return (v/1e3).toFixed(0)+'k';
      return fmtN(v,0);
    }
    if(unit==='kg'){
      if(Math.abs(v)>=1000) return fmtN(v/1000,1)+'t';
      return fmtN(v,0);
    }
    return fmtN(v, v>=100?0:1);
  };
  const tipQty=v=>fmtQty(v,unit,{from:'toz'});

  // LBMA
  const lbma=DATA.inventories.lbma.series;
  lineChart($('#ch-lbma'), [
    {id:'gold_l', data:lbma.map(r=>[r[0], fromToz(r[1], unit)]), fmt:v=>fmtAxis(v)+' '+unitLabel(unit)},
    {id:'silver_r', data:lbma.map(r=>[r[0], fromToz(r[2], unit)]), axis:'R', fmt:v=>fmtAxis(v)+' '+unitLabel(unit)}
  ], {fmtL:fmtAxis, fmtR:fmtAxis, yLabelL:t('y_gold'), yLabelR:t('y_silver'), ...win});

  // SHFE
  const sh=DATA.inventories.shfe.series;
  lineChart($('#ch-shfe'), [
    {id:'shfe_au', data:sh.map(r=>[r[0], fromKg(r[1], unit)]), fmt:v=>fmtAxis(v)+' '+unitLabel(unit)},
    {id:'shfe_ag', data:sh.map(r=>[r[0], fromKg(r[2], unit)]), axis:'R', fmt:v=>fmtAxis(v)+' '+unitLabel(unit)}
  ], {fmtL:fmtAxis, fmtR:fmtAxis, yLabelL:t('y_gold'), yLabelR:t('y_silver'), ...win});

  // COMEX gold stacked-ish lines
  const cg=DATA.inventories.comex_gold.series;
  lineChart($('#ch-comex-au'), [
    {id:'registered', data:cg.map(r=>[r[0], fromToz(r[2], unit)]), fmt:v=>fmtAxis(v)+' '+unitLabel(unit)},
    {id:'eligible', data:cg.map(r=>[r[0], fromToz(r[4], unit)]), fmt:v=>fmtAxis(v)+' '+unitLabel(unit)},
    {id:'pledged', data:cg.map(r=>[r[0], fromToz(r[3], unit)]), fmt:v=>fmtAxis(v)+' '+unitLabel(unit)},
    {id:'combined', data:cg.map(r=>[r[0], fromToz(r[5], unit)]), fmt:v=>fmtAxis(v)+' '+unitLabel(unit)}
  ], {fmtL:fmtAxis, yLabelL:unitLabel(unit), zeroMax:true, ...win});

  const cs=DATA.inventories.comex_silver.series;
  if(cs.length){
    lineChart($('#ch-comex-ag'), [
      {id:'registered', data:cs.map(r=>[r[0], fromToz(r[2], unit)]), fmt:v=>fmtAxis(v)+' '+unitLabel(unit)},
      {id:'eligible', data:cs.map(r=>[r[0], fromToz(r[4], unit)]), fmt:v=>fmtAxis(v)+' '+unitLabel(unit)},
      {id:'combined', data:cs.map(r=>[r[0], fromToz(r[5], unit)]), fmt:v=>fmtAxis(v)+' '+unitLabel(unit)}
    ], {fmtL:fmtAxis, yLabelL:unitLabel(unit), zeroMax:true, ...win});
  } else {
    $('#ch-comex-ag').innerHTML='<p class="note">No archived COMEX silver stock files were retrieved.</p>';
  }

  // depositories
  function shortDep(n){
    return n.replace('INTERNATIONAL DEPOSITORY SERVICES OF DELAWARE','IDS of Delaware')
      .replace('MANFRA, TORDELLA & BROOKES, LLC','Manfra, Tordella & Brookes')
      .replace('LOOMIS INTERNATIONAL (US) LLC','Loomis International')
      .replace('JP MORGAN CHASE BANK NA','J.P. Morgan Chase')
      .replace('ASAHI DEPOSITORY LLC','Asahi Depository')
      .replace('STONEX PRECIOUS METALS LLC','StoneX Precious Metals')
      .replace('TEXAS PRECIOUS METALS, LLC','Texas Precious Metals')
      .replace('MALCA-AMIT USA, LLC','Malca-Amit USA')
      .replace('MALCA-AMIT ARMORED, INC.','Malca-Amit Armored')
      .replace('CNT DEPOSITORY, INC.','CNT Depository')
      .replace("BRINK'S, INC.","Brink's")
      .replace('HSBC BANK, USA','HSBC Bank USA')
      .replace('DELAWARE DEPOSITORY','Delaware Depository');
  }
  const auDep=DATA.inventories.comex_gold.latest?.depositories||[];
  stackedBarH($('#ch-dep-au'), auDep
    .map(d=>({name:shortDep(d.name), parts:[
      {id:'registered', v:fromToz(d.registered||0, unit)},
      {id:'pledged', v:fromToz(d.pledged||0, unit)},
      {id:'eligible', v:fromToz(d.eligible||0, unit)}
    ]}))
    .sort((a,b)=> (b.parts.reduce((s,p)=>s+p.v,0))-(a.parts.reduce((s,p)=>s+p.v,0))),
    {fmt:v=>fmtAxis(v)+' '+unitLabel(unit)}
  );
  const agDep=(DATA.inventories.comex_silver.latest?.depositories||[]).filter(d=>(d.total||0)>0);
  stackedBarH($('#ch-dep-ag'), agDep
    .map(d=>({name:shortDep(d.name), parts:[
      {id:'registered', v:fromToz(d.registered||0, unit)},
      {id:'eligible', v:fromToz(d.eligible||0, unit)}
    ]}))
    .sort((a,b)=> (b.parts.reduce((s,p)=>s+p.v,0))-(a.parts.reduce((s,p)=>s+p.v,0))),
    {fmt:v=>fmtAxis(v)+' '+unitLabel(unit)}
  );

  // SHFE warehouses
  const wh=DATA.inventories.shfe.warehouses||[];
  stackedBarH($('#ch-shfe-wh'), wh.map(w=>({
    name:w.name,
    parts:[{id:'onwarrant', v:fromKg(w.this_kg, unit)}]
  })), {fmt:v=>fmtAxis(v)+' '+unitLabel(unit)});

  // venue comparison table
  const tb=$('#tbl-venue-snap');
  const inv=DATA.inventories, lb=inv.lbma.latest;
  const rows=[
    [t('row_lbma_au'), inv.lbma.as_of, fmtQty(lb.gold_toz,unit), t('row_lbma_au_def')],
    [t('row_lbma_ag'), inv.lbma.as_of, fmtQty(lb.silver_toz,unit), t('row_lbma_ag_def')],
    [t('row_comex_au'), inv.comex_gold.as_of_report, fmtQty(inv.comex_gold.latest?.totals_toz?.combined,unit), t('row_comex_au_def')],
    [t('row_comex_au_reg'), inv.comex_gold.as_of_report, fmtQty(inv.comex_gold.latest?.totals_toz?.registered,unit), t('row_comex_au_reg_def')],
    [t('row_comex_ag'), inv.comex_silver.as_of_report, fmtQty(inv.comex_silver.latest?.totals_toz?.combined,unit), t('row_comex_ag_def')],
    [t('row_shfe_au'), inv.shfe.as_of, fmtQty(inv.shfe.latest?.gold_kg,unit,{from:'kg'}), t('row_shfe_au_def')],
    [t('row_shfe_ag'), inv.shfe.as_of, fmtQty(inv.shfe.latest?.silver_kg,unit,{from:'kg'}), t('row_shfe_ag_def')],
  ];
  tb.innerHTML='<thead><tr><th>'+t('th_series')+'</th><th>'+t('th_asof')+'</th><th class="n">'+t('th_holdings')+'</th><th>'+t('th_def')+'</th></tr></thead><tbody>'+
    rows.map(r=>`<tr><td>${r[0]}</td><td class="asof">${fmtD(r[1])||r[1]}</td><td class="n">${r[2]}</td><td>${r[3]}</td></tr>`).join('')+
    '</tbody>';
}


/* ---------- monthly global vault stock (pmbug-style) ---------- */
const VS_FN = {
  silver:{lbma:[1], etf_london:[2], lbma_ff:[3], comex:[4], etf_ny:[2], comex_ff:[5], shfe:[6], sge:[6], china:[6], pslv:[7], mcx:[8]},
  gold:{lbma:[1], etf_london:[2], lbma_ff:[3], comex:[4], etf_ny:[2], comex_ff:[5], shfe:[6], sge:[7], phys:[8]}
};
const VS_SUB = {etf_london:1, etf_ny:1, sge:0};
function renderVaultStock(){
  const tb=$('#tbl-vault'); if(!tb) return;
  const V=DATA.vault_stock;
  const metal=$('#vs-metal [aria-pressed="true"]')?.dataset.metal || 'silver';
  if(!V||!V[metal]||!V.months){ tb.innerHTML='<tbody><tr><td>'+t('no_data')+'</td></tr></tbody>'; return; }
  // always metric tonnes, like the reference table (the page unit switch does not apply here)
  const conv=x=>x;
  const dec=1;
  const fmtV=x=>x==null?'—':fmtN(conv(x),dec);
  const dateLine=c=>{
    if(!c||!c.dates||!c.dates.length) return '';
    const ds=c.dates.map(d=>new Date(d+'T00:00:00Z').toLocaleDateString(dateLocale(),{day:'numeric',month:'short',timeZone:'UTC'})).join(' / ');
    return '<span class="d">'+(c.approx?t('vs_approx_asof',{d:ds}):t('vs_asof',{d:ds}))+'</span>';
  };
  const cell=c=>c?`<td class="n">${c.approx?'≈ ':''}${fmtV(c.t)}${dateLine(c)}</td>`:'<td class="n na">—</td>';
  const head='<thead><tr><th>'+t('vs_th_market')+'</th><th class="n">'+fmtD(V.months.this)+'</th><th class="n">'+fmtD(V.months.last)+'</th><th class="n">'+t('vs_th_diff')+'</th></tr></thead>';
  const body=V[metal].map(r=>{
    const fn=(VS_FN[metal][r.id]||[]).map(n=>n).join(',');
    const lbl=t('vs_'+metal+'_'+r.id)+(fn?`<sup>${fn}</sup>`:'');
    let diff='<td class="n na">—</td>';
    if(r.diff!=null){
      const cls=r.diff>0?'up':(r.diff<0?'down':'');
      const dv=conv(r.diff);
      diff=`<td class="n ${cls}">${dv>0?'+':''}${fmtN(dv,dec)}</td>`;
    }
    const cls=[r.bold?'ff':'', VS_SUB[r.id]?'sub':''].filter(Boolean).join(' ');
    const gapCells=r.gap?`<td class="n na" colspan="3">${t('vs_gap')}</td>`:cell(r.this)+cell(r.last)+diff;
    return `<tr class="${cls}"><td>${lbl}</td>${gapCells}</tr>`;
  }).join('');
  tb.innerHTML=head+'<tbody>'+body+'</tbody>';
  $('#vs-note').innerHTML=t('vs_note');
  $('#vs-fn').innerHTML=t('vs_fn_'+metal+'_html');
  const ft=$('#tbl-vault-funds');
  if(ft){
    const F=(V.funds||[]).filter(f=>f.metal===metal);
    ft.innerHTML='<thead><tr><th>'+t('vs_f_fund')+'</th><th>'+t('vs_f_vault')+'</th><th>'+t('th_asof')+'</th><th class="n">'+t('vs_th_t')+'</th></tr></thead><tbody>'+
      F.map(f=>`<tr><td><a href="${f.url}" target="_blank" rel="noopener">${f.fund}</a></td><td>${t('vs_vault_'+(f.vault==='London'?'ldn':'ny'))}</td><td class="asof">${fmtD(f.date)}</td><td class="n">${fmtN(f.tonnes,1)}</td></tr>`).join('')+'</tbody>';
  }
}

function renderFutures(){
  const sec=$('#futures');
  const win=chipWindow(sec);
  const gcf=DATA.prices.gcf; // [d, close, vol]
  const sif=DATA.prices.sif;
  lineChart($('#ch-vol-au'), [
    {id:'vol_au', data:gcf.map(r=>[r[0], r[2]]).filter(p=>p[1]>0), fmt:v=>t('fmt_contracts',{n:fmtN(v,0)})}
  ], {fmtL:v=>fmtN(v,0), yLabelL:t('y_contracts'), ...win, zeroMax:true});
  lineChart($('#ch-vol-ag'), [
    {id:'vol_ag', data:sif.map(r=>[r[0], r[2]]).filter(p=>p[1]>0), fmt:v=>t('fmt_contracts',{n:fmtN(v,0)})}
  ], {fmtL:v=>fmtN(v,0), yLabelL:t('y_contracts'), ...win, zeroMax:true});
  lineChart($('#ch-oi'), [
    {id:'oi_au', data:DATA.futures.oi_gold, fmt:v=>t('fmt_contracts',{n:fmtN(v,0)})},
    {id:'oi_ag', data:DATA.futures.oi_silver, axis:'R', fmt:v=>t('fmt_contracts',{n:fmtN(v,0)})}
  ], {fmtL:v=>fmtN(v,0), fmtR:v=>fmtN(v,0), yLabelL:t('y_oi_au'), yLabelR:t('y_oi_ag'), ...win, zeroMax:true});

  const cl=DATA.futures.lbma_clearing; // month, g moz, g val, g tr, s moz, s val, s tr
  lineChart($('#ch-clearing'), [
    {id:'clear_au', data:cl.map(r=>[r[0], r[1]]), fmt:v=>t('fmt_moz',{n:fmtN(v,1)})},
    {id:'clear_ag', data:cl.map(r=>[r[0], r[4]]), axis:'R', fmt:v=>t('fmt_moz',{n:fmtN(v,1)})}
  ], {fmtL:v=>fmtN(v,1), fmtR:v=>fmtN(v,0), yLabelL:t('y_moz_au'), yLabelR:t('y_moz_ag'), ...win, t0: win.span==null ? rangeAfter('2016-01-01') : undefined, zeroMax:true});
}

function renderPrices(){
  const win=chipWindow($('#ch-prices').closest('section'));
  lineChart($('#ch-prices'), [
    {id:'lbma_pm', data:DATA.prices.lbma_pm, fmt:v=>fmtUSD(v,2)},
    {id:'gcf', data:DATA.prices.gcf.map(r=>[r[0], r[1]]), fmt:v=>fmtUSD(v,1)},
    {id:'sif80', data:DATA.prices.sif.map(r=>[r[0], r[1]*80]), axis:'R', fmt:v=>fmtUSD(v/80,2)}
  ], {fmtL:v=>fmtUSD(v,0), fmtR:v=>fmtUSD(v/80,1), yLabelL:t('y_usd_oz'), yLabelR:t('y_metals'), ...win});
  // SGE vs LBMA in USD
  // convert SGE CNY/g to USD/oz with daily CNY
  const cny=new Map(DATA.drivers.cny);
  function cnyOnOrBefore(d){
    // walk back a few days
    let dt=d;
    for(let i=0;i<10;i++){
      if(cny.has(dt)) return cny.get(dt);
      const t=parseD(dt)-86400000;
      dt=new Date(t).toISOString().slice(0,10);
    }
    return null;
  }
  const sgeUsd=DATA.prices.sge_pm.map(([d,v])=>{
    const fx=cnyOnOrBefore(d);
    return [d, fx? v*U.grams_per_toz/fx : null];
  }).filter(p=>p[1]!=null);
  lineChart($('#ch-sge'), [
    {id:'lbma_pm', data:DATA.prices.lbma_pm, fmt:v=>fmtUSD(v,2)},
    {id:'sge', data:sgeUsd, fmt:v=>fmtUSD(v,2)}
  ], {fmtL:v=>fmtUSD(v,0), yLabelL:t('y_usd_oz'), ...win, t0: win.span==null ? rangeAfter('2023-11-01') : undefined});

  // ratio
  const gmap=new Map(DATA.prices.gcf.map(r=>[r[0], r[1]]));
  const ratio=DATA.prices.sif.map(([d,v])=>{
    const g=gmap.get(d); return [d, g&&v? g/v : null];
  }).filter(p=>p[1]);
  lineChart($('#ch-ratio'), [
    {id:'ratio_comex', data:ratio, fmt:v=>fmtN(v,1)},
    {id:'ratio_clear', data:DATA.prices.clearing_implied.map(r=>[r[0], r[3]]), fmt:v=>fmtN(v,1), dashed:true}
  ], {fmtL:v=>fmtN(v,1), yLabelL:t('g_ratio_t'), ...win});
}

function renderPositioning(){
  const metal=$('#pos-metal [aria-pressed="true"]')?.dataset.metal || 'gold';
  const pts=DATA.positioning[metal];
  const win=chipWindow($('#positioning'));
  const col=metal==='gold'?cssVar('--gold'):cssVar('--silver');
  lineChart($('#ch-cot-net'), [
    {id:'mm_net', data:pts.map(p=>[p.date, p.managed_money_net]), fmt:v=>fmtN(v,0)},
    {id:'prod_net', data:pts.map(p=>[p.date, p.producer_net]), fmt:v=>fmtN(v,0)},
    {id:'swap_net', data:pts.map(p=>[p.date, p.swap_net]), fmt:v=>fmtN(v,0)}
  ], {fmtL:v=>fmtN(v,0), yLabelL:t('y_contracts'), ...win});
  lineChart($('#ch-cot-mm'), [
    {id:'mm_long', data:pts.map(p=>[p.date, p.managed_money_long]), fmt:v=>fmtN(v,0)},
    {id:'mm_short', data:pts.map(p=>[p.date, p.managed_money_short]), fmt:v=>fmtN(v,0)},
    {id:'oi_r', data:pts.map(p=>[p.date, p.open_interest]), axis:'R', fmt:v=>fmtN(v,0)}
  ], {fmtL:v=>fmtN(v,0), fmtR:v=>fmtN(v,0), yLabelL:t('y_contracts'), yLabelR:t('g_oi_t'), ...win, zeroMax:true});
  const last=pts[pts.length-1];
  $('#cot-latest').innerHTML = last ? t('cot_latest', {
    metal: t(metal==='gold'?'metal_word_gold':'metal_word_silver'),
    date: fmtD(last.date),
    oi: fmtN(last.open_interest,0),
    mmNet: fmtN(last.managed_money_net,0),
    mmL: fmtN(last.managed_money_long,0),
    mmS: fmtN(last.managed_money_short,0),
    prNet: fmtN(last.producer_net,0),
    swNet: fmtN(last.swap_net,0),
    unitHint: t(metal==='gold'?'cot_unit_au':'cot_unit_ag')
  }) : '';
}

function renderDrivers(){
  const win=chipWindow($('#drivers'));
  // gold daily: prefer LBMA PM where available, else GC=F
  const gcf=DATA.prices.gcf.map(r=>[r[0], r[1]]);
  const pm=DATA.prices.lbma_pm;
  lineChart($('#ch-drv-real'), [
    {id:'gcf', data:gcf, fmt:v=>fmtUSD(v,1)},
    {id:'lbma_pm', data:pm, fmt:v=>fmtUSD(v,2)},
    {id:'real', data:DATA.drivers.dfii10, axis:'R', fmt:v=>t('fmt_pct',{n:fmtN(v,2)})}
  ], {fmtL:v=>fmtUSD(v,0), fmtR:v=>fmtN(v,2)+'%', yLabelL:t('y_usd_oz'), yLabelR:t('y_pct'), ...win});
  lineChart($('#ch-drv-dollar'), [
    {id:'gcf', data:gcf, fmt:v=>fmtUSD(v,1)},
    {id:'dollar', data:DATA.drivers.dollar, axis:'R', fmt:v=>fmtN(v,2)}
  ], {fmtL:v=>fmtUSD(v,0), fmtR:v=>fmtN(v,1), yLabelL:t('y_usd_oz'), yLabelR:t('y_idx'), ...win});
  lineChart($('#ch-drv-rates'), [
    {id:'effr', data:DATA.drivers.effr, fmt:v=>t('fmt_pct',{n:fmtN(v,2)})},
    {id:'dgs10', data:DATA.drivers.dgs10, fmt:v=>t('fmt_pct',{n:fmtN(v,2)})},
    {id:'be', data:DATA.drivers.breakeven10, fmt:v=>t('fmt_pct',{n:fmtN(v,2)})}
  ], {fmtL:v=>fmtN(v,1)+'%', yLabelL:t('y_pct'), ...win});
  lineChart($('#ch-drv-oil'), [
    {id:'gcf', data:gcf, fmt:v=>fmtUSD(v,1)},
    {id:'sif80', data:DATA.prices.sif.map(r=>[r[0], r[1]*80]), fmt:v=>fmtUSD(v/80,2)},
    {id:'wti', data:DATA.drivers.wti, axis:'R', fmt:v=>fmtUSD(v,2)}
  ], {fmtL:v=>fmtUSD(v,0), fmtR:v=>fmtUSD(v,0), yLabelL:t('y_metals'), yLabelR:t('y_wti'), ...win});
  renderLease(win);
  renderSilverLeasePrice(win);
  lineChart($('#ch-drv-cpi'), [
    {id:'cpi', data:DATA.drivers.cpi_yoy, fmt:v=>t('fmt_pct',{n:fmtN(v,2)})},
    {id:'be', data:DATA.drivers.breakeven10, fmt:v=>t('fmt_pct',{n:fmtN(v,2)})}
  ], {fmtL:v=>fmtN(v,1)+'%', yLabelL:t('y_pct'), ...win, t0: win.span==null ? rangeAfter('2018-01-01') : undefined});
}

function leaseFmt(v){ return (v>0?'+':'')+fmtN(v,2)+'%'; }
function leasePair(p){
  const m=/^(SI|GC)([A-Z]\d\d)\/(?:SI|GC)([A-Z]\d\d)$/.exec(p||'');
  return m ? `${m[1]} ${m[2]}→${m[3]}` : (p||'');
}
function renderLease(win){
  const host=$('#ch-drv-lease'); if(!host) return;
  const L=DATA.lease&&DATA.lease.series;
  if(!L||!L.silver||!L.silver.length){ host.innerHTML='<p class="note">'+t('no_data')+'</p>'; fillLegend(host,[]); return; }
  const all=[].concat(L.silver,L.gold||[]).map(p=>parseD(p[0])).filter(Number.isFinite);
  const dataMin=Math.min(...all), dataMax=Math.max(...all);
  // the series is short (history starts mid-2026): never pad the axis back to 3y/5y/10y
  const t0 = win.span!=null ? Math.max(dataMin, dataMax-win.span) : dataMin;
  const lines=[
    {id:'lease_silver', data:L.silver, fmt:leaseFmt},
    {id:'lease_gold', data:L.gold||[], fmt:leaseFmt}
  ];
  lineChart(host, lines, {fmtL:v=>fmtN(v,1)+'%', yLabelL:t('y_lease'), includeZero:true, t0, t1:dataMax});
}

function renderSilverLeasePrice(win){
  const host=$('#ch-drv-silver-lease-price'); if(!host) return;
  const S=(DATA.lease&&DATA.lease.series&&DATA.lease.series.silver)||[];
  if(!S.length){ host.innerHTML='<p class="note">'+t('no_data')+'</p>'; fillLegend(host,[]); return; }
  const times=S.map(p=>parseD(p[0])).filter(Number.isFinite);
  const dataMin=Math.min(...times), dataMax=Math.max(...times);
  // lease history starts mid-2026: never pad the axis back to 3y/5y/10y
  const t0 = win && win.span!=null ? Math.max(dataMin, dataMax-win.span) : dataMin;
  const price=(DATA.prices&&DATA.prices.sif||[]).map(r=>[r[0], r[1]]);
  barLineChart(host,
    [{id:'slp_lease', data:S, fmt:leaseFmt}],
    [{id:'slp_price', data:price, fmt:v=>fmtUSD(v,2)}],
    {fmtL:v=>fmtN(v,1)+'%', fmtR:v=>fmtUSD(v,1), yLabelL:t('y_lease'), yLabelR:t('y_sif_usd_oz'), t0, t1:dataMax});
}


/* ---------- CME margin requirements ---------- */
function marginPctAt(steps, iso){
  let v=null;
  for(const [d,p] of steps){ if(d<=iso) v=p; else break; }
  return v;
}
function renderMargins(){
  const sec=$('#margins'); if(!sec) return;
  const M=DATA.margins;
  const hostP=$('#ch-margin-pct'), hostU=$('#ch-margin-usd');
  if(!M||!M.steps||!M.steps.gold||!M.steps.gold.length){
    [hostP,hostU].forEach(h=>{ if(h){ h.innerHTML='<p class="note">'+t('no_data')+'</p>'; fillLegend(h,[]); } });
    return;
  }
  const win=chipWindow(sec);
  const gcf=DATA.prices.gcf.map(r=>[r[0], r[1]]);
  const sif=DATA.prices.sif.map(r=>[r[0], r[1]]);
  const startIso=M.start||M.steps.gold[0][0];
  const lastIso=(gcf.length?gcf[gcf.length-1][0]:M.steps.gold[M.steps.gold.length-1][0]);
  // calendar-day step series: the rate in force on each day (flat between changes, vertical at a change)
  const days=[];
  for(let tm=parseD(startIso), end=parseD(lastIso); tm<=end; tm+=86400000) days.push(new Date(tm).toISOString().slice(0,10));
  const pctAu=days.map(d=>[d, marginPctAt(M.steps.gold,d)]);
  const pctAg=days.map(d=>[d, marginPctAt(M.steps.silver,d)]);
  const pf=v=>fmtN(v,1)+'%';
  const common={t0: parseD(startIso), t1: parseD(lastIso)};
  const o=Object.assign({}, common);
  if(win.span!=null){ delete o.t0; o.span=win.span; }
  lineChart(hostP, [
    {id:'margin_au', data:pctAu, fmt:pf},
    {id:'margin_ag', data:pctAg, fmt:pf}
  ], Object.assign({fmtL:v=>fmtN(v,0)+'%', yLabelL:t('y_margin_pct'), zeroMax:true}, o));
  const oz=M.contracts;
  const usd=(rows,steps,size)=>rows.filter(r=>r[0]>=startIso).map(r=>{ const p=marginPctAt(steps,r[0]); return p==null?null:[r[0], r[1]*size*p/100]; }).filter(Boolean);
  const uAu=usd(gcf, M.steps.gold, oz.gold.oz), uAg=usd(sif, M.steps.silver, oz.silver.oz);
  const uf=v=>'$'+fmtN(v,0);
  lineChart(hostU, [
    {id:'margin_usd_au', data:uAu, fmt:uf},
    {id:'margin_usd_ag', data:uAg, fmt:uf}
  ], Object.assign({fmtL:v=>'$'+fmtN(v/1000,0)+'k', yLabelL:t('y_margin_usd'), zeroMax:true}, o));
  // latest line
  const L=M.latest||{};
  let html='';
  if(L.gold&&L.silver){
    html=t('mrg_latest',{g:fmtN(L.gold.pct,1), gd:fmtD(L.gold.date), gf:L.gold.from==null?'—':fmtN(L.gold.from,1),
                         s:fmtN(L.silver.pct,1), sd:fmtD(L.silver.date), sf:L.silver.from==null?'—':fmtN(L.silver.from,1)});
    if(uAu.length&&uAg.length){
      html+=' '+t('mrg_usd_latest',{date:fmtD(lastIso), gu:uf(uAu[uAu.length-1][1]), su:uf(uAg[uAg.length-1][1])});
    }
  }
  $('#margin-latest').innerHTML=html;
  // change log
  const tb=$('#tbl-margins');
  const rows=(M.events||[]).map(e=>{
    const metal=t(e.metal==='gold'?'metal_gold':'metal_silver');
    const chg=e.from==null ? t('mrg_from_usd',{to:fmtN(e.to,1)}) : fmtN(e.from,1)+'% → '+fmtN(e.to,1)+'%';
    const label=t(e.type==='cme_notice'?'mrg_notice_cme':'mrg_notice_news',{n:e.notice});
    const link=e.url?`<a href="${e.url}" target="_blank" rel="noopener">${label}</a>`:label;
    return `<tr><td class="asof">${fmtD(e.date)}</td><td>${metal}</td><td>${chg}</td><td>${e.hrp==null?'—':fmtN(e.hrp,1)+'%'}</td><td>${link}</td></tr>`;
  }).join('');
  tb.innerHTML='<thead><tr><th>'+t('th_effective')+'</th><th>'+t('th_metal')+'</th><th>'+t('th_change')+'</th><th>'+t('th_hrp')+'</th><th>'+t('th_notice')+'</th></tr></thead><tbody>'+rows+'</tbody>';
}

function renderSources(){
  const box=$('#src-list');
  box.innerHTML=DATA.sources.map((s,i)=>`<div class="src"><strong>${i+1}. ${s.name||''}</strong><br>
    ${s.url?`<a href="${s.url}" target="_blank" rel="noopener">${s.url}</a><br>`:''}
    ${s.page?`Page: <a href="${s.page}" target="_blank" rel="noopener">${s.page}</a><br>`:''}
    ${s.accessed?`${t('src_accessed')} ${s.accessed}. `:''}${s.series?s.series+'. ':''}
    ${s.notes?`<span style="color:var(--muted)">${s.notes}</span>`:''}
  </div>`).join('');
  $('#gap-list').innerHTML=(DATA.gaps||[]).map(g=>{
    const x=gapText(g);
    return `<div class="gap"><h3>${x.topic}</h3><p class="note" style="margin:0">${x.detail}</p></div>`;
  }).join('');
}

function renderAll(){
  renderKpis();
  renderInventoryCharts();
  renderVaultStock();
  renderFutures();
  renderPrices();
  renderPositioning();
  renderMargins();
  renderDrivers();
}

function init(){
  applyTheme();
  applyI18n();
  $all('[data-theme-btn]').forEach(b=>b.addEventListener('click',()=>{
    state.theme=b.dataset.themeBtn;
    localStorage.setItem('gsx-theme', state.theme);
    applyTheme();
    renderAll();
  }));
  $all('[data-unit-btn]').forEach(b=>b.addEventListener('click',()=>{
    state.unit=b.dataset.unitBtn;
    applyUnit();
  }));
  $all('[data-lang-btn]').forEach(b=>b.addEventListener('click',()=>{
    state.lang=b.dataset.langBtn;
    applyLang();
  }));
  $all('.bar nav button').forEach(b=>b.addEventListener('click',()=>{
    const id=b.dataset.go;
    document.getElementById(id)?.scrollIntoView({behavior:'smooth',block:'start'});
  }));
  bindRanges($('#inventories'), renderInventoryCharts);
  bindRanges($('#futures'), renderFutures);
  bindRanges($('#prices-block'), renderPrices);
  bindRanges($('#positioning'), renderPositioning);
  bindRanges($('#margins'), renderMargins);
  bindRanges($('#drivers'), renderDrivers);
  $all('#vs-metal button').forEach(b=>b.addEventListener('click',()=>{
    $all('#vs-metal button').forEach(x=>x.setAttribute('aria-pressed', x===b?'true':'false'));
    renderVaultStock();
  }));
  $all('#pos-metal button').forEach(b=>b.addEventListener('click',()=>{
    $all('#pos-metal button').forEach(x=>x.setAttribute('aria-pressed', x===b?'true':'false'));
    renderPositioning();
  }));
  renderSources();
  applyUnit();
  if(window.matchMedia) window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', ()=>{ if(state.theme==='auto') renderAll(); });
  window.addEventListener('resize', ()=>{ clearTimeout(window.__r); window.__r=setTimeout(renderAll, 120); });
}
// init is started by the boot loader in index.html
