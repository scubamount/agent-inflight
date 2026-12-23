// SPDX-License-Identifier: Apache-2.0
// The drip for things that are not a diver: the letters of a headline, a sun, a screen. Upright lines run from their lower edge.
//   const d = drip(); d.draw(canvas, letters(h2, section, 3), { reach: .4, drop: 200 });
// One hidden WebGL canvas draws all of them. Each visible canvas has one pixel for each cell. Returns null where WebGL 2 is missing.
const FRAG = `#version 300 es
precision highp float;
uniform vec2 R; uniform vec3 hush; uniform vec4 box; uniform float melt, run, drop, rest, reach, fall, bleed, cover, stop, only, open, slip, seed, tone, heat, probe; uniform sampler2D P, Q; out vec4 O;
const vec3 INK=vec3(.0314,.0431,.0510), CARBON=vec3(.2275,.2549,.2784), FLAME=vec3(1.,.4706,.2235);
float hash(vec2 p){ return fract(sin(dot(p,vec2(41.3,289.1)))*43758.5453); }
float bayer(vec2 p){ ivec2 q=ivec2(p)&7; int x=q.x^q.y, y=q.y; int v=((x&1)<<5)|((y&1)<<4)|(((x>>1)&1)<<3)|(((y>>1)&1)<<2)|(((x>>2)&1)<<1)|((y>>2)&1); return (float(v)+.5)/64.; }
vec4 pic(vec2 c){ vec2 t=(c+.5-box.xy)/box.zw; if(t.x<0.||t.y<0.||t.x>=1.||t.y>=1.) return vec4(0); return textureLod(P,vec2(t.x,1.-t.y),0.); }
// 1 ink, 2 white, 3 Flame. With tone the picture has its own colours, and its light decides between white and ink.
float code(vec4 s, float a){ if(tone<.5) return s.r-s.b>.3?3.:s.g>.5?2.:1.; return dot(s.rgb,vec3(.3,.59,.11))>a?2.:1.; }
vec3 tint(float k, vec2 c){ vec3 v=k>2.5?FLAME:k>1.5?vec3(1):INK; return k>1.5&&c.y>=hush.x&&c.y<hush.y&&c.x<hush.z?CARBON:v; }
void main(){
  vec2 c=floor(gl_FragCoord.xy); float id=floor(c.x/2.), band=floor(id/5.), r1=hash(vec2(id,1.)), r2=hash(vec2(band,2.)), j=mix(r1,r2,.8);
  // The first pass has one row. For each column it finds the lower edge of the picture, and the place and the colour of its line.
  if(probe>.5){
    float x=id*2.+1., e=-1., L=0.; vec4 s=vec4(0), v;
    for(int i=0;i<2048;i++){ float y=box.y+float(i); if(y>=box.y+box.w) break; v=pic(vec2(x,y)); if(e<0.&&v.a>.5){ e=y; L=mix(e+2.,box.y+box.w,smoothstep(0.,1.,clamp(melt*1.5-.5*j,0.,1.))); } if(e>=0.){ if(y>L&&s.a>.5) break; if(v.a>.5) s=v; } }
    if(e<0.){ O=vec4(0); return; }
    float k=code(s,.10+.80*mix(hash(vec2(band,4.)),hash(vec2(id,4.)),.42)); if(hash(vec2(band,11.))<heat) k=3.;
    L=clamp(L,0.,4095.); e=clamp(e,0.,4095.); O=vec4(floor(L/16.),mod(L,16.)*16.+floor(e/256.),mod(e,256.),k*60.)/255.; return;
  }
  vec4 q=floor(texelFetch(Q,ivec2(int(c.x),0),0)*255.+.5); float k=floor(q.a/60.+.5), L=q.r*16.+floor(q.g/16.), e=mod(q.g,16.)*256.+q.b;
  if(k>.5&&c.y<L){
    bool wide=abs(id-band*5.-2.)<.5+floor(hash(vec2(band,13.))*3.), runs=wide&&hash(vec2(band,7.))<bleed*(mod(band,2.)<1.?1.25:.2), more=wide&&hash(vec2(band,9.))<cover; float g=clamp(reach*1.7-.7*r2,0.,1.), far=.12+.88*pow(mix(r1,r2,.55),1.5), gone=clamp(fall*1.6-.6*r2,0.,1.);
    float end=e-drop*(runs?max(rest*(.35+.65*mix(r1,r2,.6)),far*g):more?far*g:0.);
    if(only==1.||c.y<end||(only>1.5&&e-end<2.)||(gone>0.&&c.y>mix(L,0.,gone))||(only<1.5&&!runs&&c.y<e-24.&&fract((c.y+run*(.4+r2))/(30.+90.*r1))<.06)||(only>1.5&&c.y<stop+stop*.22*r1*r1)){ O=vec4(0); return; }
    O=vec4(tint(k,c),1.); return;
  }
  if(only>1.5||hash(floor(c/24.)+3.)>open){ O=vec4(0); return; }
  float row=floor(c.y/13.); vec4 s=pic(vec2(c.x+floor(step(.55,hash(vec2(row,seed)))*(hash(vec2(seed,row))-.5)*slip*70.),c.y)); O=s.a>.5?vec4(tint(code(s,bayer(c)),c),1.):vec4(0);
}`;
export function drip() {
  const canvas = document.createElement('canvas'), gl = canvas.getContext('webgl2', { alpha: true, premultipliedAlpha: false, antialias: false, preserveDrawingBuffer: true });
  if (!gl) return null;
  const shader = (type, source) => { const s = gl.createShader(type); gl.shaderSource(s, source); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s)); return s; };
  const NUMBERS = { melt: 0, run: 0, drop: 120, rest: .18, reach: 0, fall: 0, bleed: .5, cover: .7, stop: 0, only: 0, open: 1, slip: 0, seed: 1, tone: 0, heat: 0 }, shown = new Map(); let u, lines, side, wide, made;
  const texture = (how) => { const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t); for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, how], [gl.TEXTURE_MAG_FILTER, how], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v); return t; };
  const make = () => {
    const p = gl.createProgram(); gl.attachShader(p, shader(gl.VERTEX_SHADER, '#version 300 es\nvoid main(){vec2 v=vec2((gl_VertexID<<1)&2,gl_VertexID&2);gl_Position=vec4(v*2.-1.,0,1);}')); gl.attachShader(p, shader(gl.FRAGMENT_SHADER, FRAG)); gl.linkProgram(p); if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p)); gl.useProgram(p); gl.bindVertexArray(gl.createVertexArray());
    u = Object.fromEntries(['R', 'hush', 'box', 'probe', 'P', 'Q', ...Object.keys(NUMBERS)].map((n) => [n, gl.getUniformLocation(p, n)])); gl.uniform1i(u.P, 0); gl.uniform1i(u.Q, 1); made = new WeakMap(); wide = 0;
    gl.activeTexture(gl.TEXTURE1); lines = texture(gl.NEAREST); side = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, side); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, lines, 0); gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.activeTexture(gl.TEXTURE0);
  };
  /**
   * to: a 2D canvas. picture: a canvas, an image or a video. What is transparent in it does not drip.
   * width, height: cells of the canvas. at, size: where the picture lies in it, in cells from the upper left. live: read the picture again, because it has changed.
   * bleed: the share of the lines that hang at rest, and rest: how much of the drop they fill. reach: 0 to 1, how much of the drop the lines fill. drop: cells. cover: the share of the other lines. fall: 0 to 1, how far they have let go and run off.
   * melt: 0 to 1, how much of the picture itself is lines. run: how far the gaps in the lines have run. stop: the row, from below, where the lines end.
   * only: 1 for the picture without lines, 2 for lines alone, to lay them over the page. hush: [from, to, end], rows from below that print in carbon because words lie on them, and the column where the words end.
   * tone: 1 for a picture with colours of its own. It prints in white and ink, and heat is the share of its lines that are Flame. open: 0 to 1, the share of the picture that is a print. slip, seed: rows that slide.
   */
  const draw = (to, picture, o = {}) => { shown.set(to, [picture, o]); paint(to, picture, o); }, paint = (to, picture, { width = to.width, height = to.height, at = [0, 0], size = [picture.width, picture.height], hush = [0, 0], live = false, ...o }) => {
    if (canvas.width < width) canvas.width = width; if (canvas.height < height) canvas.height = height; if (to.width !== width || to.height !== height) { to.width = width; to.height = height; }
    let t = made.get(picture); if (!t) made.set(picture, t = texture(gl.LINEAR)); else gl.bindTexture(gl.TEXTURE_2D, t); if (live || !t.full) { gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, picture); t.full = true; }
    gl.uniform2f(u.R, width, height); gl.uniform4f(u.box, at[0], height - at[1] - size[1], ...size); gl.uniform3f(u.hush, hush[0], hush[1], hush[2] ?? 1e6); for (const k in NUMBERS) gl.uniform1f(u[k], o[k] ?? NUMBERS[k]);
    gl.activeTexture(gl.TEXTURE1); if (wide !== width) { gl.bindTexture(gl.TEXTURE_2D, lines); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, width, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, null); wide = width; }
    gl.bindTexture(gl.TEXTURE_2D, null); gl.bindFramebuffer(gl.FRAMEBUFFER, side); gl.viewport(0, 0, width, 1); gl.uniform1f(u.probe, 1); gl.drawArrays(gl.TRIANGLES, 0, 3); gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.uniform1f(u.probe, 0); gl.bindTexture(gl.TEXTURE_2D, lines); gl.activeTexture(gl.TEXTURE0);
    gl.viewport(0, 0, width, height); gl.drawArrays(gl.TRIANGLES, 0, 3);
    const x = to.getContext('2d'); x.clearRect(0, 0, width, height); x.drawImage(canvas, 0, canvas.height - height, width, height, 0, 0, width, height);
  };
  try { make(); } catch { return null; }
  canvas.addEventListener('webglcontextlost', (e) => e.preventDefault()); canvas.addEventListener('webglcontextrestored', () => { make(); for (const [to, [picture, o]] of shown) paint(to, picture, o); });
  return { draw };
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
