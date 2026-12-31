"use strict";
// Aggregate within the fixed exercise. No keyboard event, key name, or
// per-repetition timing series is part of the submitted object.
function quantile(xs, p) {
  const sorted = [...xs].sort((a,b) => a-b);
  const x = (sorted.length-1)*p, i = Math.floor(x);
  return sorted[i] + (x-i)*(sorted[Math.ceil(x)]-sorted[i]);
}
const median = xs => quantile(xs,.5);
const iqr = xs => quantile(xs,.75)-quantile(xs,.25);
const fraction = (xs, f) => xs.filter(f).length/xs.length;

function summarize(rows) {
  const z = [3,4,1,3,8,5,3,1,3,2]; // play music
  const records = rows.flatMap(r => z.slice(0,-1).map((a,i) =>
    ({a,b:z[i+1],h:r[i],d:r[i+10],u:r[i+10]-r[i]})));
  const holds = rows.flatMap(r => r.slice(0,10));
  const h = records.map(r=>r.h), d = records.map(r=>r.d), u = records.map(r=>r.u);
  const overlap = fraction(u,t=>t<0), pause = fraction(d,t=>t>.5);
  const positions = rows[0].map((_,i)=>median(rows.map(r=>r[i])));
  for (let i=0;i<9;i++) positions.push(median(rows.map(r=>r[10+i]-r[i])));
  for (const xs of [holds,d,u]) positions.push(median(xs), iqr(xs));
  positions.push(overlap,pause);
  const letters = records.filter(r=>r.a<6 && r.b<6);
  const same = letters.filter(r=>(r.a<3)===(r.b<3));
  const opposite = letters.filter(r=>(r.a<3)!==(r.b<3));
  for (const stat of [xs=>median(xs.map(r=>r.d)), xs=>median(xs.map(r=>r.u)),
                      xs=>fraction(xs,r=>r.u<0)]) positions.push(stat(same)-stat(opposite));

  // Match common/features.py v1 ordering, minimum counts and millisecond units.
  const dwell = Array.from({length:15}, (_,a)=>records.filter(r=>r.a===a).map(r=>r.h));
  const left = a=>a<3, right = a=>a>=3 && a<6;
  const groups = [[left,left],[right,right],[left,right],[right,left]].map(([f,g])=>
    records.filter(r=>f(r.a)&&g(r.b)).map(r=>r.d));
  groups.push(records.filter(r=>r.a===r.b).map(r=>r.d),
              records.filter(r=>r.b===8).map(r=>r.d), records.filter(r=>r.a===8).map(r=>r.d),
              [],[],[],[],[]);
  const med = xs=>xs.length>=3 ? 1000*median(xs) : null;
  const spread = xs=>xs.length>=5 ? 1000*iqr(xs) : null;
  const zones = [...dwell.map(med), ...dwell.map(spread), ...groups.map(med), ...groups.map(spread)];
  const common = [0,1,2,3,4,5,8];
  for (const a of common) for (const b of common)
    zones.push(med(records.filter(r=>r.a===a&&r.b===b).map(r=>r.d)));
  zones.push(med(h), spread(h), med(d), spread(d), med(u), overlap, pause,
             ...dwell.map(xs=>xs.length/records.length));
  return {zones,positions};
}

const el = id=>document.getElementById(id);
const pad = el("pad"), start = el("start"), stop = el("stop");
const targets = [..."play music"].map(c=>c===" " ? "Space" : "Key"+c.toUpperCase());
const token = location.hash.slice(1);
history.replaceState(null,"",location.pathname);
let rows=[], down=[], hold=[], active=false, step=0;
function paint() {
  el("phrase").replaceChildren(...[..."play␣music"].map((c,i)=>{
    const s=document.createElement("span");
    s.textContent=c;
    s.className=!active ? "" : i<down.length ? "hit" : i===down.length ? "target" : "";
    return s;
  }));
}
function reset() {
  active=false; rows=[]; down=[]; hold=[]; stop.disabled=true; paint();
}
function cancel() {
  if (!active) return;
  reset(); start.disabled=false;
  el("hint").textContent="Unfinished block cleared.";
}
async function exchange(data) {
  start.disabled=true;
  try {
    const response=await fetch("/block/"+(data ? step+1 : 0),{
      method:"POST", headers:{Authorization:"Bearer "+token,"Content-Type":"application/json"},
      body:data ? JSON.stringify(data) : undefined, redirect:"error", credentials:"omit"
    });
    if (!response.ok) throw new Error();
    const {phase,completed,limit}=await response.json();
    step=completed;
    el("phase").textContent=phase.toUpperCase()+" · "+step+" / "+limit+" blocks";
    el("progress").max=limit; el("progress").value=step;
    el("state").textContent=step===limit ? "Session complete. You can close this tab." :
      (step ? "Block saved. " : "")+"Ready for block "+(step+1)+" of "+limit+".";
    start.disabled=step===limit;
  } catch {
    el("state").textContent="Unable to confirm progress. Reopen your original invitation or ask the researcher.";
  }
}
start.onclick=()=>{
  reset(); active=true; start.disabled=true; stop.disabled=false;
  el("hint").textContent="Repetition 1 of 5"; paint(); pad.focus();
};
stop.onclick=cancel; pad.onblur=cancel; window.addEventListener("blur",cancel);
document.addEventListener("visibilitychange",()=>{if (document.hidden) cancel();});
pad.onkeydown=e=>{
  if (!active) return;
  if (e.ctrlKey||e.metaKey||e.altKey||e.isComposing||e.code==="Escape"||e.code==="Tab") {
    cancel(); return;
  }
  e.preventDefault();
  if (e.repeat) return;
  if (e.code!==targets[down.length]) {
    down=[]; hold=[]; el("hint").textContent="Try this repetition again, starting with P.";
  } else {
    down.push(e.timeStamp);
    el("hint").textContent="Repetition "+(rows.length+1)+" of 5";
  }
  paint();
};
pad.onkeyup=e=>{
  if (!active) return;
  const i=targets.indexOf(e.code);
  if (i<0||i>=down.length||hold[i]!==undefined) return;
  hold[i]=(e.timeStamp-down[i])/1000;
  if (down.length!==10 || !targets.every((_,j)=>hold[j]!==undefined)) return;
  const row=hold.concat(down.slice(1).map((t,j)=>(t-down[j])/1000));
  if (row.some(t=>t<0||t>120)) {cancel(); return;}
  rows.push(row); down=[]; hold=[];
  if (rows.length===5) {
    const data=summarize(rows);
    reset(); el("hint").textContent="Five repetitions complete.";
    el("state").textContent="Submitting timing summaries…"; exchange(data);
  } else {
    el("hint").textContent="Repetition "+(rows.length+1)+" of 5"; paint();
  }
};
if (/^[A-Za-z0-9_-]{43}$/.test(token)) exchange();
else el("phase").textContent="Invitation required";
