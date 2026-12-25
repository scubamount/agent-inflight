// SPDX-License-Identifier: Apache-2.0
// The diver who wears the family mask. A figure from distance functions, one sample for each cell, printed in white, ink and Flame.
//   const d = diver(canvas); d.sign('M8 4v23l6-6...'); d.draw({ yaw: .2 });
// ell, smin, cap, box and poly come from the articles of Inigo Quilez, https://iquilezles.org/articles/, MIT License. THIRD-PARTY.txt has the text and travels with this file.
// The canvas has one pixel for each cell. Show it larger with image-rendering: pixelated. Returns null where WebGL 2 is missing.
const FRAG = `#version 300 es
precision highp float;
uniform vec2 R, at, turn; uniform vec3 look, hush; uniform float slip, seed, open, zoom, blocks, melt, run, tail, reach, fall, bleed, stop, cover, only, probe, crew, rows, paper; uniform sampler2D S, Q; out vec4 O; vec2 T; float who, n;
const vec3 INK=vec3(.0314,.0431,.0510), CARBON=vec3(.2275,.2549,.2784), FLAME=vec3(1.,.4706,.2235);
const vec2 V[11] = vec2[](vec2(7,15),vec2(57,15),vec2(61,19),vec2(61,40),vec2(53,50),vec2(40,50),vec2(32,42),vec2(24,50),vec2(11,50),vec2(3,40),vec2(3,19));
const float U = .0268;
float ell(vec3 p, vec3 r){ float a=length(p/r), b=length(p/(r*r)); return a*(a-1.)/b; }
float smin(float a,float b,float k){ float h=max(k-abs(a-b),0.)/k; return min(a,b)-h*h*k*.25; }
float cap(vec3 p, vec3 a, vec3 b, float r){ vec3 q=p-a,c=b-a; return length(q-c*clamp(dot(q,c)/dot(c,c),0.,1.))-r; }
float box(vec3 p, vec3 b, float r){ vec3 q=abs(p)-b+r; return length(max(q,0.))+min(max(q.x,max(q.y,q.z)),0.)-r; }
float cylz(vec3 p, float r, float h, float k){ vec2 d=vec2(length(p.xy)-r+k,abs(p.z)-h+k); return min(max(d.x,d.y),0.)+length(max(d,0.))-k; }
float poly(vec2 p){ float d=dot(p-V[0],p-V[0]), s=1.; for(int i=0,j=10;i<11;j=i,i++){ vec2 e=V[j]-V[i],w=p-V[i],b=w-e*clamp(dot(w,e)/dot(e,e),0.,1.); d=min(d,dot(b,b)); bvec3 c=bvec3(p.y>=V[i].y,p.y<V[j].y,e.x*w.y>e.y*w.x); if(all(c)||all(not(c))) s=-s; } return s*sqrt(d); }
vec2 face(vec3 p){ return vec2(p.x/U+32., 32.5-(p.y-.10)/U); }
mat2 rot(float a){ float c=cos(a),s=sin(a); return mat2(c,-s,s,c); }
vec3 head(vec3 p){ p.yz=rot(T.y)*p.yz; p.xz=rot(T.x)*p.xz; return p; }
float hose(vec3 p, float side){ p.x*=side; float d=1e3; vec3 a=vec3(.24,-.52,.96), b=vec3(1.12,-.62,.98), c=vec3(1.18,-1.75,.1), q=a; for(int i=1;i<=9;i++){ float t=float(i)/9.; vec3 n=mix(mix(a,b,t),mix(b,c,t),t); d=min(d,cap(p,q,n,.072)); q=n; } return d*.95; }
// x: distance, y: material. 1 hood, 2 skin, 3 mask, 4 skirt, 5 regulator, 6 hose, 7 suit, 8 strap, 9 purge
vec2 map(vec3 w){
  vec3 p=head(w); vec2 r;
  float hood=max(ell(p,vec3(.83,1.06,.93)),-ell(p-vec3(0,-.20,1.0),vec3(.60,.64,.90))); r=vec2(hood,1.);
  float skin=smin(ell(p,vec3(.76,.98,.86)),ell(p-vec3(0,-.50,.20),vec3(.50,.50,.62)),.2); if(skin<r.x) r=vec2(skin,2.);
  // The polygon and the hoses cost most, so they count only where their boxes are nearer than what is found already.
  // Beside the mask the bend stays as it is at the edge. If it went on, a ray would step through the glass of a turned head.
  float qx=clamp(p.x,-.78,.78), bend=.98-.50*qx*qx; vec2 bx=max(abs(p.xy-vec2(0,.10))-vec2(.7772,.469),0.), sl=vec2(abs(p.z-bend)-.10,abs(p.z-(.70-.42*qx*qx))-.24); float near=length(vec2(length(bx),max(min(sl.x,sl.y),0.)))-.10;
  if(near*.8<r.x){ float d2=poly(face(p))*U; vec2 e=vec2(d2,sl.x); float m=(min(max(e.x,e.y),0.)+length(max(e,0.))-.015)*.8; if(m<r.x) r=vec2(m,3.);
    e=vec2(d2+.075,sl.y); m=(min(max(e.x,e.y),0.)+length(max(e,0.))-.02)*.8; if(m<r.x) r=vec2(m,4.); }
  float st=max(ell(p,vec3(.875,1.10,.97)),max(abs(p.y-.12)-.085,p.z-.55)); if(st<r.x) r=vec2(st,8.);
  vec3 g=p-vec3(0,-.55,1.02); float reg=cylz(g,.285,.13,.05); reg=min(reg,box(g-vec3(0,-.27,-.05),vec3(.36,.085,.13),.05)); reg=min(reg,cap(g,vec3(0,0,-.1),vec3(0,.02,-.35),.13)); if(reg<r.x) r=vec2(reg,5.);
  float pur=cylz(g-vec3(0,0,.13),.17,.05,.02); if(pur<r.x) r=vec2(pur,9.);
  vec3 hb=max(abs(vec3(abs(p.x),p.yz)-vec3(.71,-1.135,.54))-vec3(.56,.72,.54),0.); if(length(hb)*.95<r.x){ float h=hose(vec3(abs(p.x),p.yz),1.); if(h<r.x) r=vec2(h,6.); }
  float su=smin(cap(w,vec3(0,-.75,-.12),vec3(0,-1.7,-.2),.47),ell(w-vec3(0,-2.35,-.25),vec3(1.95,.95,.80)),.5); if(su<r.x) r=vec2(su,7.);
  float col=max(abs(length((w.xz+vec2(0,.15))*vec2(1.,1.05))-.52)-.05,abs(w.y+1.22-.12*w.z)-.10); if(col<r.x) r=vec2(col,8.);
  vec3 b=w; b.x=abs(b.x)-.66; float bs=max(su-.055,max(abs(b.x+.12*(w.y+2.))-.15,-w.z-.6)); if(bs<r.x) r=vec2(bs,8.);
  return r;
}
vec3 nor(vec3 p){ vec2 e=vec2(.004,0); return normalize(vec3(map(p+e.xyy).x-map(p-e.xyy).x,map(p+e.yxy).x-map(p-e.yxy).x,map(p+e.yyx).x-map(p-e.yyx).x)); }
float hash(vec2 p){ return fract(sin(dot(p,vec2(41.3,289.1)))*43758.5453); }
float bayer(vec2 p){ ivec2 q=ivec2(p)&7; int x=q.x^q.y, y=q.y, v=((x&1)<<5)|((y&1)<<4)|(((x>>1)&1)<<3)|(((y>>1)&1)<<2)|(((x>>2)&1)<<1)|((y>>2)&1); return (float(v)+.5)/64.; }
// Words lie here, so the print is carbon. The change has a ragged edge, column by column.
bool quiet(vec2 c){ float k=floor(c.x/2.); return hush.y>0.&&c.x<hush.z&&c.y>=hush.x-(hush.x>0.?floor(9.*pow(hash(vec2(k,9.)),2.)):0.)&&c.y<hush.y+floor(14.*pow(hash(vec2(k,6.)),2.)); }
// Where a diver of the crew looks
vec2 aim(float n, vec2 eye, float W, float H){ float r=hash(vec2(n,5.)); vec2 d=(eye-look.xy)/vec2(W*2.6,H*1.5); return mix(vec2((r-.5)*.5,(fract(r*7.)-.5)*.12),vec2(clamp(d.x,-.46,.46),clamp(d.y,-.34,.34)),look.z); }
// One sample of the print: a is the threshold between white and ink. In a crew the hoses reach over to the next diver, beside: -1 or 1, and wide: one place, in units of the view.
vec4 shade(vec2 uv, float a, float beside, float wide, vec2 other){
  vec3 ro=vec3(0,-.28,5.6), rd=normalize(vec3(uv*.40,-1.)); float t=3.4; vec2 h; bool hit=false;
  for(int i=0;i<72;i++){ h=map(ro+rd*t); if(h.x<.0022){hit=true;break;} t+=h.x; if(t>9.) break; }
  if(beside!=0.){ vec2 mine=T, h2; vec3 r2=normalize(vec3((uv.x-beside*wide)*.40,uv.y*.40,-1.)); float t2=3.4; bool hit2=false; T=other; for(int i=0;i<72;i++){ h2=map(ro+r2*t2); if(h2.x<.0022){hit2=true;break;} t2+=h2.x; if(t2>9.) break; } if(hit2&&(!hit||t2<t)){ hit=true; t=t2; h=h2; rd=r2; who+=beside; } else T=mine; }
  if(!hit) return vec4(0);
  vec3 p=ro+rd*t, nn=nor(p), q=head(p), L=normalize(vec3(-.55,.75,.75)), B=normalize(vec3(.95,.25,-.35)), Hh=normalize(L-rd), plate=paper>.5?INK:FLAME, mark=paper>.5?FLAME:INK;
  float dif=max(dot(nn,L),0.), rim=pow(max(dot(nn,B),0.),1.4)*.9, fr=pow(1.-max(dot(nn,-rd),0.),3.), sp=pow(max(dot(nn,Hh),0.),28.), ao=clamp(map(p+nn*.12).x/.12,0.,1.)*.6+.4, l=0.; int id=int(h.y+.5);
  if(id==3){ vec2 f=face(q); if(abs(q.z-(.98-.50*q.x*q.x)-.10)<.045){ float sig=texture(S,vec2((who+f.x/64.)/n,f.y/64.)).r; return vec4(sig>.5?mark:plate,1.); } return vec4(.25+dif*.6>a?plate:mark,1.); }
  if(id==1) l=(.10+.42*dif)*ao+rim*.75+sp*.55+fr*.10;
  else if(id==2) l=(.30+.80*dif)*ao+rim*.3;
  else if(id==4) l=.05+.16*dif+rim*.3+sp*.4;
  else if(id==5) l=(.12+.55*dif)*ao+rim*.6+sp*.8;
  else if(id==9){ l=(.35+.7*dif); float ring=length(q.xy-vec2(0,-.55)); if(abs(ring-.12)<.018) l=.0; }
  else if(id==6){ float rib=step(.5,fract((q.y*1.6+abs(q.x)*1.1)*9.)); l=(.10+.5*dif)*mix(.45,1.,rib)+rim*.7+sp*.3; }
  else if(id==7){ l=(.07+.34*dif)*ao+rim*.8+sp*.25; if(abs(p.x)<.012) l=0.; }
  else l=(.22+.62*dif)*ao+rim*.5;
  return vec4(smoothstep(.06,.86,clamp(l,0.,1.))>a?vec3(1):INK,1.);
}
void main(){
  vec2 c=floor(gl_FragCoord.xy); float cols=max(crew,1.), lanes=max(rows,1.), W=R.x/cols, P=R.y/lanes, H=P-tail, col=floor(c.x/W), up=probe>.5?c.y:floor(c.y/P); n=cols*lanes;
  if(probe<.5){ c.y-=up*P; if(lanes>1.&&c.y<tail){ O=vec4(0); return; } }
  who=col+(lanes-1.-up)*cols; vec2 foot=vec2((col+at.x)*W,tail+at.y*H); T=turn;
  if(crew>0.) T=aim(who,vec2(foot.x,foot.y+H*.16+up*P),W,H);
  if(probe<.5){ float row=floor(c.y/13.); c.x=clamp(c.x+floor(step(.55,hash(vec2(row,seed)))*(hash(vec2(seed,row))-.5)*slip*70.),0.,R.x-1.); }
  // Below a ragged edge each column repeats one sample, so the figure falls apart into lines. probe takes that sample once for each column, into Q.
  if(melt>=0.){
    float id=floor(c.x/2.), band=floor(id/5.), r1=hash(vec2(id,1.)), r2=hash(vec2(band,2.)), j=mix(r1,r2,.8), ux=(id*2.+1.-foot.x)/H*2./zoom, q=ux*1.087, sh=(-2.07+.95*sqrt(max(0.,1.-q*q)))/2.12;
    float L=(abs(ux)<.25?-.50:sh-.03)-.26*j; L=mix(L,.20+.24*j,smoothstep(0.,1.,clamp(melt*1.5-.5*j,0.,1.))); 
    // Runs come off the lower edge of the mask, wherever the head turns.
    float nose=(ux*1.83+sin(T.x)*1.03)/cos(T.x), a=abs(nose)/U; bool runs=a<25.&&hash(vec2(band,7.))<bleed*(mod(band,2.)<1.?1.25:.2)&&abs(id-band*5.-2.)<.5+floor(hash(vec2(band,13.))*3.); if(runs) L=max(L,(.28+(.10+(33.7-min(min(50.,42.+a),76.25-a*1.25))*U)*cos(T.y)-sin(T.y)*1.03)/1.83);
    if(probe>.5){ O=shade(vec2(ux,L),.10+.80*mix(hash(vec2(band,4.)),hash(vec2(id,4.)),.42),0.,0.,T); return; }
    if((c.y+.5-foot.y)/H*2./zoom<L){
      float far=clamp(reach*1.7-.7*r2,0.,1.)*(.30+.70*mix(r1,r2,.5)), gone=clamp(fall*1.6-.6*r2,0.,1.), gap=fract((c.y+run*(.4+r2))/(30.+90.*r1));
      if(only==1.||(!runs&&only<1.5&&mix(hash(vec2(id,7.)),hash(vec2(floor(id/3.),8.)),.5)<.5*smoothstep(.3,.9,melt))||c.y<tail*(1.-far)||(gone>0.&&c.y>mix(foot.y+(L*.5*H*zoom),0.,gone))||(gap<.06&&only<1.5&&!runs)||(only>1.5&&((!runs&&hash(vec2(band,9.))>cover)||c.y<stop+stop*.22*r1*r1))){ O=vec4(0); return; }
      vec4 x=texelFetch(Q,ivec2(int(c.x),int(up)),0); if(x.a<.5||(x.r<.1&&(only>1.5||c.y<tail))){ O=vec4(0); return; }
      O=x.r>.1&&quiet(c)?vec4(CARBON,1.):x; return;
    }
  }
  if(only>1.5||probe>.5){ O=vec4(0); return; }
  vec2 blk=floor(c/24.), mid0=((blk+.5)*24.-foot)/H*2./zoom; bool clear=(abs(mid0.x)<.52&&mid0.y>-.12&&mid0.y<.50)||(abs(mid0.x)<.36&&mid0.y>-.42&&mid0.y<0.); float hh=hash(blk+3.), k=clear||blocks<.5?1.:hh>.88?6.:hh>.74?3.:1.; if(open<1.) k=max(k,exp2(floor((1.-clamp(open*1.7-hash(blk)*.7,0.,1.))*4.5)));
  float side=c.x<foot.x?-1.:1.; if(cols<2.||col+side<0.||col+side>=cols) side=0.;
  O=shade(((floor(c/k)+.5)*k-foot)/H*2./zoom,bayer(c),side,W/H*2./zoom,side==0.?T:aim(who+side,vec2(foot.x+side*W,foot.y+H*.16+up*P),W,H)); if(O.a>.5&&O.r>.1&&quiet(c)) O.rgb=CARBON;
}`;
/** Gives a canvas the cells that W by H needs. A cell is a whole number of screen pixels, or the dots get thick and thin columns at 125% and 150%. */
export function cells(canvas, W, H) {
  const px = devicePixelRatio || 1, cell = Math.max(1, Math.round((innerWidth < 700 ? 2 : 3) * px)) / px, width = Math.max(1, Math.ceil(W / cell)), height = Math.max(1, Math.ceil(H / cell));
  canvas.style.width = `${width * cell}px`; canvas.style.height = `${height * cell}px`; return { cell, width, height };
}
export function diver(canvas) {
  const gl = canvas.getContext('webgl2', { alpha: true, premultipliedAlpha: false, antialias: false, preserveDrawingBuffer: true });
  if (!gl) return null;
  const shader = (type, source) => { const s = gl.createShader(type); gl.shaderSource(s, source); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s)); return s; };
  let u, lines, side, wide, signs, last;
  const make = () => {
    const p = gl.createProgram(); gl.attachShader(p, shader(gl.VERTEX_SHADER, '#version 300 es\nvoid main(){vec2 v=vec2((gl_VertexID<<1)&2,gl_VertexID&2);gl_Position=vec4(v*2.-1.,0,1);}')); gl.attachShader(p, shader(gl.FRAGMENT_SHADER, FRAG)); gl.linkProgram(p); if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p)); gl.useProgram(p); gl.bindVertexArray(gl.createVertexArray());
    u = Object.fromEntries(['R', 'at', 'turn', 'hush', 'look', 'slip', 'seed', 'open', 'zoom', 'blocks', 'melt', 'run', 'tail', 'reach', 'fall', 'bleed', 'stop', 'cover', 'only', 'probe', 'crew', 'rows', 'paper', 'S', 'Q'].map((n) => [n, gl.getUniformLocation(p, n)]));
    gl.uniform1i(u.S, 0); gl.uniform1i(u.Q, 1);
    // The colour of each line, one row of cells for each row of divers
    lines = gl.createTexture(); side = gl.createFramebuffer(); wide = ''; gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, lines); for (const k of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_2D, k, gl.NEAREST); gl.bindFramebuffer(gl.FRAMEBUFFER, side); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, lines, 0); gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, gl.createTexture()); for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
  };
  const pad = document.createElement('canvas'), x = pad.getContext('2d');
  /** The mask shows the prompt, and the geometry of a project or, with no geometry, the line of the family. A crew takes a list. */
  const sign = (d) => {
    signs = d; const list = [d].flat(); pad.width = 256 * list.length; pad.height = 256; x.fillStyle = '#000'; x.fillRect(0, 0, pad.width, 256); x.strokeStyle = '#fff'; x.lineCap = 'square'; x.lineJoin = 'miter'; x.miterLimit = 10;
    list.forEach((g, i) => { x.setTransform(4, 0, 0, 4, 256 * i, 0); x.lineWidth = 3.5; x.stroke(new Path2D('M12 24l7 7-7 7')); if (g) { x.translate(29, 19); x.scale(.76, .76); x.lineWidth = 3.1; x.stroke(new Path2D(g)); } else x.stroke(new Path2D('M32 38h13')); });
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, pad);
  };
  /**
   * width, height: cells. at: where the diver stands, in shares from the lower left. zoom, yaw, pitch: the pose.
   * melt: how much of the figure is lines, 0 at rest to 1, or -1 for a whole body. run: how far the gaps in the lines have run. tail: cells under the frame where only lines hang, reach: how much of it they fill, and fall: how far they have let go and run off, 0 to 1.
   * only: 1 for the figure without lines, 2 for lines alone, to lay them over words. cover: the share of the lines in that second print, and stop: the row where they end.
   * bleed: the share of the lines that run from the mask itself, also at rest.
   * crew: how many divers stand in a row, and rows: how many rows; look: [x, y, 0 to 1], the cell they look at. paper: 1 to print on Flame.
   * hush: [from, to, end], rows that print in carbon because words lie on them, and the column where the words end.
   * slip: 1 to 0 while rows slide. open: 0 to 1 while it arrives. blocks: 0 for an even print.
   */
  const draw = (o = {}) => { last = o; paint(o); }, paint = ({ width = canvas.width, height = canvas.height, at = [.5, .6], yaw = .2, pitch = .02, look = [0, 0, 0], hush = [0, 0], ...o }) => {
    if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; }
    const all = { zoom: 1.3, slip: 0, seed: 1, open: 1, blocks: 1, melt: 0, run: 0, tail: 0, reach: .2, fall: 0, bleed: 0, stop: 0, cover: 1, only: 0, crew: 0, rows: 1, paper: 0, ...o };
    gl.uniform2f(u.R, width, height); gl.uniform2f(u.turn, yaw, pitch); gl.uniform2f(u.at, ...at); gl.uniform3f(u.look, ...look); gl.uniform3f(u.hush, hush[0], hush[1], hush[2] ?? 1e6); for (const k in all) if (u[k]) gl.uniform1f(u[k], all[k]);
    if (all.melt >= 0) {
      gl.activeTexture(gl.TEXTURE1); if (wide !== `${width} ${all.rows}`) { gl.bindTexture(gl.TEXTURE_2D, lines); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, width, all.rows, 0, gl.RGBA, gl.UNSIGNED_BYTE, null); wide = `${width} ${all.rows}`; }
      gl.bindTexture(gl.TEXTURE_2D, null); gl.bindFramebuffer(gl.FRAMEBUFFER, side); gl.viewport(0, 0, width, all.rows); gl.uniform1f(u.probe, 1); gl.drawArrays(gl.TRIANGLES, 0, 3); gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.uniform1f(u.probe, 0); gl.bindTexture(gl.TEXTURE_2D, lines); gl.activeTexture(gl.TEXTURE0);
    }
    gl.viewport(0, 0, width, height);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  };
  try { make(); } catch { return null; }
  // A phone can take the graphics away from a page in the background. When it gives them back, the picture is made again.
  canvas.addEventListener('webglcontextlost', (e) => e.preventDefault()); canvas.addEventListener('webglcontextrestored', () => { make(); sign(signs); if (last) paint(last); });
  sign();
  return { draw, sign };
}
