// SPDX-License-Identifier: Apache-2.0
// The drip for things that are not a diver: the letters of a headline, a sun, a screen. Upright lines run from their lower edge.
//   const d = drip(ready); d.draw(canvas, letters(h2, section, 3), { reach: .4, drop: 200 });
// One hidden WebGL canvas draws all of them. Each visible canvas has one pixel for each cell. Returns null where WebGL 2 is missing.
// Two programs. The first one goes up each column of the picture once: it finds the lower edge, and then the place and the colour of the line. It has one row, and it runs only when the picture or the melt changes. The second one prints.
const HEAD = `#version 300 es
precision highp float; precision highp int; precision highp usampler2D;
uniform vec4 box; uniform float tone; uniform sampler2D P;
float hash(vec2 p){ return fract(sin(dot(p,vec2(41.3,289.1)))*43758.5453); }
vec4 pic(vec2 c){ vec2 t=(c+.5-box.xy)/box.zw; if(t.x<0.||t.y<0.||t.x>=1.||t.y>=1.) return vec4(0); return textureLod(P,vec2(t.x,1.-t.y),0.); }
// 1 ink, 2 white, 3 Flame. With tone the picture has its own colours, and its light decides between white and ink.
float code(vec4 s, float a){ if(tone<.5) return s.r-s.b>.3?3.:s.g>.5?2.:1.; return dot(s.rgb,vec3(.3,.59,.11))>a?2.:1.; }
`;
const FIND = HEAD + `uniform float melt, heat, part; uniform int most; uniform usampler2D E; out uvec4 O;
void main(){
  float id=floor(gl_FragCoord.x/2.), x=id*2.+1.; O=uvec4(0);
  // Part 0: the lower edge
  if(part<.5){ for(int i=0;i<most;i++){ float y=box.y+float(i); if(y>=box.y+box.w) return; if(pic(vec2(x,y)).a>.5){ O=uvec4(uint(i)+1u); return; } } return; }
  // Part 1: how far up the column is a line, and the colour of the picture there
  int first=int(texelFetch(E,ivec2(int(gl_FragCoord.x),0),0).r)-1; if(first<0) return;
  float band=floor(id/5.), e=box.y+float(first), L=mix(e+2.,box.y+box.w,smoothstep(0.,1.,clamp(melt*1.5-.5*mix(hash(vec2(id,1.)),hash(vec2(band,2.)),.8),0.,1.))); int at=int(min(floor(L-box.y),ceil(box.w)-1.)); vec4 s=vec4(0);
  for(int i=0;i<most;i++){ s=pic(vec2(x,box.y+float(at-i))); if(s.a>.5||at-i<=first) break; }
  float k=code(s,.10+.80*mix(hash(vec2(band,4.)),hash(vec2(id,4.)),.42)); if(hash(vec2(band,11.))<heat) k=3.;
  // A place between two rows moves the edge up by up to 3840 rows, and then the column has no line. So while a picture melts, most columns vanish and few become lines. The sites were drawn with that, and it stays.
  L=clamp(L,0.,4095.); e=clamp(e,0.,4095.); float mid=floor(min(mod(L,16.)*16.+floor(e/256.),255.)+.5);
  O=uvec4(uint(floor(L/16.)*16.+floor(mid/16.)),(uint(mod(mid,16.)*256.+mod(e,256.))<<2)|uint(k),0,0);
}`;
const PRINT = HEAD + `uniform vec3 hush; uniform float run, drop, rest, reach, fall, bleed, cover, stop, only, open, slip, seed; uniform usampler2D Q; out vec4 O;
const vec3 INK=vec3(.0314,.0431,.0510), CARBON=vec3(.2275,.2549,.2784), FLAME=vec3(1.,.4706,.2235);
float bayer(vec2 p){ ivec2 q=ivec2(p)&7; int x=q.x^q.y, y=q.y; int v=((x&1)<<5)|((y&1)<<4)|(((x>>1)&1)<<3)|(((y>>1)&1)<<2)|(((x>>2)&1)<<1)|((y>>2)&1); return (float(v)+.5)/64.; }
vec3 tint(float k, vec2 c){ vec3 v=k>2.5?FLAME:k>1.5?vec3(1):INK; return k>1.5&&c.y>=hush.x&&c.y<hush.y&&c.x<hush.z?CARBON:v; }
void main(){
  vec2 c=floor(gl_FragCoord.xy); uvec2 q=texelFetch(Q,ivec2(int(c.x),0),0).xy; float k=float(q.y&3u), L=float(q.x), e=float(q.y>>2); O=vec4(0);
  if(k>.5&&c.y<L){
    if(only==1.) return; float id=floor(c.x/2.), band=floor(id/5.), r1=hash(vec2(id,1.)), r2=hash(vec2(band,2.));
    bool wide=abs(id-band*5.-2.)<.5+floor(hash(vec2(band,13.))*3.), runs=wide&&hash(vec2(band,7.))<bleed*(mod(band,2.)<1.?1.25:.2), more=wide&&hash(vec2(band,9.))<cover; float g=clamp(reach*1.7-.7*r2,0.,1.), far=.12+.88*pow(mix(r1,r2,.55),1.5), gone=clamp(fall*1.6-.6*r2,0.,1.);
    float end=e-drop*(runs?max(rest*(.35+.65*mix(r1,r2,.6)),far*g):more?far*g:0.);
    if(c.y<end||(only>1.5&&e-end<2.)||(gone>0.&&c.y>mix(L,0.,gone))||(only<1.5&&!runs&&c.y<e-24.&&fract((c.y+run*(.4+r2))/(30.+90.*r1))<.06)||(only>1.5&&c.y<stop+stop*.22*r1*r1)) return;
    O=vec4(tint(k,c),1.); return;
  }
  if(only>1.5||(open<1.&&hash(floor(c/24.)+3.)>open)) return;
  float x=c.x; if(slip>0.){ float row=floor(c.y/13.); x+=floor(step(.55,hash(vec2(row,seed)))*(hash(vec2(seed,row))-.5)*slip*70.); } vec4 s=pic(vec2(x,c.y)); if(s.a>.5) O=vec4(tint(code(s,bayer(c)),c),1.);
}`;
/** Builds programs without holding up the page. The driver works beside it, and nobody asks for the result before it says that it has one. then(programs), or then(null) if this computer cannot build them. */
const build = (gl, sources, then) => {
  const beside = gl.getExtension('KHR_parallel_shader_compile'), VERT = '#version 300 es\nvoid main(){vec2 v=vec2((gl_VertexID<<1)&2,gl_VertexID&2);gl_Position=vec4(v*2.-1.,0,1);}', wait = [...sources], made = []; let asked = 0;
  const start = () => { const p = gl.createProgram(); for (const [type, source] of [[gl.VERTEX_SHADER, VERT], [gl.FRAGMENT_SHADER, wait.shift()]]) { const s = gl.createShader(type); gl.shaderSource(s, source); gl.compileShader(s); gl.attachShader(p, s); } gl.linkProgram(p); made.push(p); gl.flush(); };
  // Without the extension a question holds the page until the answer is there. So the programs come one after another, and each one gets some time before the question.
  const look = () => {
    if (gl.isContextLost()) return then(); if (beside ? !made.every((p) => gl.getProgramParameter(p, beside.COMPLETION_STATUS_KHR)) : ++asked % 12) return setTimeout(look, 12);
    if (!made.every((p) => gl.getProgramParameter(p, gl.LINK_STATUS))) return then(gl.isContextLost() ? undefined : null); if (wait.length) { start(); return setTimeout(look, 12); } then(made);
  };
  if (beside) while (wait.length) start(); else start(); setTimeout(look);
};
/** ready() is called when the lines appear, also after the browser has taken the graphics away and given them back, and ready(false) if they never will. Until then draw() only remembers what it was asked for. */
export function drip(ready) {
  const canvas = document.createElement('canvas'), gl = canvas.getContext('webgl2', { alpha: true, premultipliedAlpha: false, antialias: false, preserveDrawingBuffer: true });
  if (!gl) return null;
  const NUMBERS = { melt: 0, run: 0, drop: 120, rest: .18, reach: 0, fall: 0, bleed: .5, cover: .7, stop: 0, only: 0, open: 1, slip: 0, seed: 1, tone: 0, heat: 0 }, shown = new Map(); let find, print, made, rows, turn = 0;
  const texture = (how) => { const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t); for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, how], [gl.TEXTURE_MAG_FILTER, how], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v); return t; };
  const names = (p) => Object.fromEntries(['hush', 'box', 'part', 'most', 'P', 'E', 'Q', ...Object.keys(NUMBERS)].map((n) => [n, gl.getUniformLocation(p, n)]));
  /** One row of whole numbers with a place for each column: [format, kind] */
  const row = (width, [format, kind]) => { gl.activeTexture(gl.TEXTURE1); const t = texture(gl.NEAREST), f = gl.createFramebuffer(); gl.texImage2D(gl.TEXTURE_2D, 0, format, width, 1, 0, kind, gl.UNSIGNED_SHORT, null); gl.bindFramebuffer(gl.FRAMEBUFFER, f); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, t, 0); gl.activeTexture(gl.TEXTURE0); return { t, f }; };
  const make = () => {
    const mine = ++turn; one.ready = false;
    build(gl, [FIND, PRINT], (all) => {
      if (mine !== turn || all === undefined) return; if (!all) return ready?.(false);
      [find, print] = all.map((p) => ({ p, u: names(p) })); gl.bindVertexArray(gl.createVertexArray()); gl.useProgram(print.p); gl.uniform1i(print.u.P, 0); gl.uniform1i(print.u.Q, 1); gl.useProgram(find.p); gl.uniform1i(find.u.P, 0); gl.uniform1i(find.u.E, 1); gl.uniform1i(find.u.most, 2048); made = new WeakMap(); rows = new WeakMap();
      one.ready = true; for (const [to, [picture, o]] of shown) paint(to, picture, o); if (!shown.size) { const dot = document.createElement('canvas'); dot.width = dot.height = 1; paint(dot, dot, {}); } ready?.();  // without a picture one empty dot is drawn, because some computers finish a program only when it draws for the first time
    });
  };
  /**
   * to: a 2D canvas. picture: a canvas, an image or a video. What is transparent in it does not drip.
   * width, height: cells of the canvas. at, size: where the picture lies in it, in cells from the upper left. live: read the picture again, because it has changed.
   * bleed: the share of the lines that hang at rest, and rest: how much of the drop they fill. reach: 0 to 1, how much of the drop the lines fill. drop: cells. cover: the share of the other lines. fall: 0 to 1, how far they have let go and run off.
   * melt: 0 to 1, how much of the picture itself is lines. run: how far the gaps in the lines have run. stop: the row, from below, where the lines end.
   * only: 1 for the picture without lines, 2 for lines alone, to lay them over the page. hush: [from, to, end], rows from below that print in carbon because words lie on them, and the column where the words end.
   * tone: 1 for a picture with colours of its own. It prints in white and ink, and heat is the share of its lines that are Flame. open: 0 to 1, the share of the picture that is a print. slip, seed: rows that slide.
   */
  const draw = (to, picture, o = {}) => { shown.set(to, [picture, o]); if (one.ready) paint(to, picture, o); }, paint = (to, picture, { width = to.width, height = to.height, at = [0, 0], size = [picture.width, picture.height], hush = [0, 0], live = false, ...o }) => {
    if (canvas.width < width) canvas.width = width; if (canvas.height < height) canvas.height = height; if (to.width !== width || to.height !== height) { to.width = width; to.height = height; }
    let t = made.get(picture); if (!t) made.set(picture, t = texture(gl.LINEAR)); else gl.bindTexture(gl.TEXTURE_2D, t); if (live || !t.full) { gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, picture); t.full = true; }
    const all = { ...NUMBERS, ...o }, box = [at[0], height - at[1] - size[1], ...size], set = ({ p, u }) => { gl.useProgram(p); gl.uniform4f(u.box, ...box); for (const k in NUMBERS) if (u[k]) gl.uniform1f(u[k], all[k]); };
    // Each canvas keeps the edge of its picture and its lines, so both are searched again only when they can have changed.
    let r = rows.get(to); if (r?.width !== width) { if (r) for (const { t, f } of [r.edge, r.line]) { gl.deleteTexture(t); gl.deleteFramebuffer(f); } rows.set(to, r = { width, edge: row(width, [gl.R16UI, gl.RED_INTEGER]), line: row(width, [gl.RG16UI, gl.RG_INTEGER]) }); }
    const from = `${box}`, start = `${all.melt} ${all.tone} ${all.heat}`, fresh = live || r.picture !== picture || r.from !== from, pass = (part, { f }, read) => { gl.uniform1f(find.u.part, part); gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, read); gl.activeTexture(gl.TEXTURE0); gl.bindFramebuffer(gl.FRAMEBUFFER, f); gl.drawArrays(gl.TRIANGLES, 0, 3); };
    if (fresh || r.start !== start) { set(find); gl.viewport(0, 0, width, 1); if (fresh) pass(0, r.edge, null); pass(1, r.line, r.edge.t); gl.bindFramebuffer(gl.FRAMEBUFFER, null); Object.assign(r, { picture, from, start }); }
    set(print); gl.uniform3f(print.u.hush, hush[0], hush[1], hush[2] ?? 1e6); gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, r.line.t); gl.activeTexture(gl.TEXTURE0); gl.viewport(0, 0, width, height); gl.drawArrays(gl.TRIANGLES, 0, 3);
    const x = to.getContext('2d'); x.clearRect(0, 0, width, height); x.drawImage(canvas, 0, canvas.height - height, width, height, 0, 0, width, height);
  };
  const one = { draw, ready: false };
  canvas.addEventListener('webglcontextlost', (e) => { e.preventDefault(); turn += 1; one.ready = false; }); canvas.addEventListener('webglcontextrestored', make);
  make(); return one;
}
/** The letters of an element as a picture with one pixel for each cell. It is as large as the element base, and the letters lie where they lie on the page. foot: only this much of each letter, in em from its base line, so that a line starts at a foot and not at an arm. */
export function letters(el, base, cell, { foot = 0, colour } = {}) {
  const box = base.getBoundingClientRect(), picture = document.createElement('canvas'), x = picture.getContext('2d'), walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT), range = document.createRange();
  picture.width = Math.max(1, Math.round(box.width / cell)); picture.height = Math.max(1, Math.round(box.height / cell)); x.scale(1 / cell, 1 / cell);
  for (let node = walk.nextNode(); node; node = walk.nextNode()) {
    const s = getComputedStyle(node.parentElement); x.font = `${s.fontWeight} ${s.fontSize} ${s.fontFamily}`; x.fillStyle = colour ?? s.color; const { fontBoundingBoxAscent: up, fontBoundingBoxDescent: down } = x.measureText('H');
    for (let i = 0; i < node.length; i++) { range.setStart(node, i); range.setEnd(node, i + 1); const r = range.getBoundingClientRect(); if (!r.width) continue; const y = r.top - box.top + (r.height - up - down) / 2 + up, em = parseFloat(s.fontSize); x.save(); if (foot) { x.beginPath(); x.rect(0, y - foot * em, box.width, (foot + .1) * em); x.clip(); } x.fillText(s.textTransform === 'uppercase' ? node.data[i].toUpperCase() : node.data[i], r.left - box.left, y); x.restore(); }
  }
  return picture;
}
