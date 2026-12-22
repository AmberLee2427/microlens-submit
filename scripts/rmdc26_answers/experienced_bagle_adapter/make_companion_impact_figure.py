"""Small offline comparison for the companion-light impact check."""

import json
from pathlib import Path

import pandas as pd

p = Path(__file__).with_name("companion_astrometry_impact")
d = pd.read_csv(p / "publishing/RMDC26_Experienced_companion_astrometry_events.csv")
d = d.loc[~d.dark_companion_all_bands].copy()
columns = ["name", "usable_epochs", "epochs_star_source_beyond_aperture_diameter", "raw_max_over_axis_sigma"]
columns += [
    m + "_" + k
    for m in ["tied_lens_light", "independent_blend"]
    for k in ["max_over_axis_sigma", "sum_squared_over_axis_sigma"]
]
data = d[columns].to_json(orient="records")
html = """<!doctype html><html><head><meta charset="utf-8"><style>
body{font-family:var(--font-sans,system-ui);color:var(--foreground,#222);margin:0}select{background:var(--card,#fff);color:inherit;border:1px solid var(--border,#bbb);padding:6px;border-radius:6px}p{line-height:1.5;margin:10px 0}.muted{color:var(--muted-foreground,#777)}svg{width:100%;height:390px;display:block}text{font-family:inherit;fill:var(--foreground,#222);font-size:11px}.grid{stroke:var(--border,#ccc);stroke-width:.6}.threshold{stroke:var(--warning,#b66b00);stroke-dasharray:5 4;stroke-width:1.4}#detail{min-height:48px;padding:8px;background:var(--secondary,#eee);border-radius:6px;font-size:13px}circle{cursor:crosshair}circle:hover{stroke:var(--foreground,#222);stroke-width:2}
</style></head><body><p><strong>Interpretation withdrawn:</strong> The fitted curves are unconstrained residual projections, not validated joint physical fits. Their counts cannot classify events as recoverable or inconsistent.</p>
<p><strong>How much of the misplaced companion light can a blend absorb?</strong></p>
<label>Remaining difference after fitting <select id="mode"><option value="independent_blend">an independent moving blend</option><option value="tied_lens_light">positions, proper motion and parallax only</option></select></label>
<svg id="plot" viewBox="0 0 700 390" role="img" aria-label="Raw and remaining centroid differences divided by uncertainty"></svg>
<div id="detail">Hover over a point for its event ID and accumulated difference.</div>
<p style="font-size:13px"><span style="color:var(--chart-1,#3185c7)">●</span> All companion/source centers within one aperture diameter &nbsp; <span style="color:var(--chart-2,#d68031)">●</span> Some outside &nbsp; <span style="color:var(--chart-3,#8c60ba)">●</span> All outside</p>
<p class="muted" style="font-size:13px">This figure tests whether a separate blend can absorb the Experienced companion-light indexing bug. Each point is one of the 125 luminous-companion events; the other 63 companions are effectively dark. The horizontal axis is the largest change from placing companion light at the correct star instead of the saved planet position. The vertical axis is the largest remainder after the selected fit. Both are vector lengths divided by the saved per-axis uncertainty, using only unsaturated observations with photometric SNR ≥ 5. Dashed lines mark a ratio of one.</p>
<p class="muted" style="font-size:13px">Both fits allow a position per filter, shared proper motion and parallax. The blend fit also allows independent blend position, proper motion and parallax, with no physical priors. Geometry and component fluxes stay fixed; no VBM calculation or export was changed. A small maximum does not guarantee a small accumulated difference. Hover shows Q = Σ(|remaining displacement|/uncertainty)², a conditional mismatch budget rather than a detection significance. Aperture colors compare center separation with the reference diameter (0.40 arcsec in F087/F146; 0.64 in F213), not a PSF-throughput cut.</p>
<script>const data=DATA;
const svg=document.getElementById('plot'), sel=document.getElementById('mode');
function render(){let mode=sel.value;const ns='http://www.w3.org/2000/svg';svg.replaceChildren();
function el(tag,a,txt){let e=document.createElementNS(ns,tag);Object.entries(a).forEach(([k,v])=>e.setAttribute(k,v));if(txt)e.textContent=txt;svg.appendChild(e);return e;}
const ymax=mode==='independent_blend'?1:4;
const x=v=>72+(Math.log10(Math.max(v,1e-3))+3)/7*594,y=v=>320-(Math.log10(Math.max(v,1e-4))+4)/(ymax+4)*288;
for(let k=-3;k<=4;k++){let xx=x(10**k);el('line',{x1:xx,x2:xx,y1:32,y2:320,class:k===0?'threshold':'grid'});el('text',{x:xx,y:340,'text-anchor':'middle'},String(10**k));}
for(let k=-4;k<=ymax;k++){let yy=y(10**k);el('line',{x1:72,x2:666,y1:yy,y2:yy,class:k===0?'threshold':'grid'});el('text',{x:64,y:yy+4,'text-anchor':'end'},String(10**k));}
el('text',{x:370,y:373,'text-anchor':'middle'},'Largest raw displacement / per-axis uncertainty (log scale)');el('text',{x:18,y:176,transform:'rotate(-90 18 176)','text-anchor':'middle'},'Largest remaining displacement / uncertainty');
for(const r of data){let wide=r.epochs_star_source_beyond_aperture_diameter,color=wide===0?'var(--chart-1,#3185c7)':wide===r.usable_epochs?'var(--chart-3,#8c60ba)':'var(--chart-2,#d68031)';let c=el('circle',{cx:x(r.raw_max_over_axis_sigma),cy:y(r[mode+'_max_over_axis_sigma']),r:4,fill:color,opacity:.8});c.addEventListener('mouseenter',()=>{document.getElementById('detail').textContent=r.name+' · raw '+r.raw_max_over_axis_sigma.toPrecision(4)+' · remaining '+r[mode+'_max_over_axis_sigma'].toPrecision(4)+' · Q = '+r[mode+'_sum_squared_over_axis_sigma'].toPrecision(4)+' · centers beyond diameter at '+(100*wide/r.usable_epochs).toFixed(1)+'% of usable epochs';});
if(mode==='independent_blend'&&r[mode+'_max_over_axis_sigma']>1){el('text',{x:x(r.raw_max_over_axis_sigma)+6,y:y(r[mode+'_max_over_axis_sigma'])+(r.name.endsWith('2023')?-9:r.name.endsWith('1116')?11:24)},r.name.slice(-4));}}
}sel.addEventListener('change',render);render();</script></body></html>""".replace(
    "DATA", data
)
(p / "companion_astrometry_impact.html").write_text(html)
