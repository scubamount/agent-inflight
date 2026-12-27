// SPDX-License-Identifier: Apache-2.0
// The diver who wears the family mask. A figure from distance functions, one sample for each cell, printed in white, ink and Flame.
//   const d = diver(canvas, ready); d.sign('M8 4v23l6-6...'); d.draw({ yaw: .2 });
// ell, smin, cap, box and poly come from the articles of Inigo Quilez, https://iquilezles.org/articles/, MIT License. THIRD-PARTY.txt has the text and travels with this file.
// The canvas has one pixel for each cell. Show it larger with image-rendering: pixelated. Returns null where WebGL 2 is missing.
// Two programs. The first one goes through the figure once for each cell and notes what lies there: how light it is, or which place of the mask. It runs only when the pose, the size or the place changes.
// The second one prints that: dots, ink, lines, words and everything that slips or falls. It is cheap, so a scroll that only moves the lines costs almost nothing.
const HEAD = `#version 300 es
precision highp float; precision highp int; precision highp usampler2D;
uniform vec2 R, at, turn; uniform vec3 look; uniform float zoom, blocks, melt, tail, bleed, crew, rows; float W, P, H, n; vec2 T;
const float U = .0268;
float hash(vec2 p){ return fract(sin(dot(p,vec2(41.3,289.1)))*43758.5453); }
// Some squares of the print are coarse: 6 or 3 cells for each sample. None of them lies on the face.
float coarse(vec2 blk, vec2 foot){ if(blocks<.5) return 1.; vec2 m=((blk+.5)*24.-foot)/H*2./zoom; if((abs(m.x)<.52&&m.y>-.12&&m.y<.50)||(abs(m.x)<.36&&m.y>-.42&&m.y<0.)) return 1.; float h=hash(blk+3.); return h>.88?6.:h>.74?3.:1.; }
`;
const FIGURE = HEAD + `uniform float low; uniform int most; out uvec4 O;
// Half of the shape of the mask. The other half is its mirror.
const vec2 V[7] = vec2[](vec2(32,15),vec2(57,15),vec2(61,19),vec2(61,40),vec2(53,50),vec2(40,50),vec2(32,42));
// Where a diver of the crew looks
vec2 aim(float n, vec2 eye){ float r=hash(vec2(n,5.)); vec2 d=(eye-look.xy)/vec2(W*2.6,H*1.5); return mix(vec2((r-.5)*.5,(fract(r*7.)-.5)*.12),vec2(clamp(d.x,-.46,.46),clamp(d.y,-.34,.34)),look.z); }
// How far up a column is lines, for its chance j
float lift(float ux, float j, float m){ float q=ux*1.087, sh=(-2.07+.95*sqrt(max(0.,1.-q*q)))/2.12; return mix((abs(ux)<.25?-.50:sh-.03)-.26*j,.20+.24*j,smoothstep(0.,1.,clamp(m*1.5-.5*j,0.,1.))); }
// The same with the runs that come off the lower edge of the mask, wherever the head turns.
float edge(float id, float band, float ux, float j, out bool runs){
  float L=lift(ux,j,melt), nose=(ux*1.83+sin(T.x)*1.03)/cos(T.x), a=abs(nose)/U; runs=a<25.&&hash(vec2(band,7.))<bleed*(mod(band,2.)<1.?1.25:.2)&&abs(id-band*5.-2.)<.5+floor(hash(vec2(band,13.))*3.);
  return runs?max(L,(.28+(.10+(33.7-min(min(50.,42.+a),76.25-a*1.25))*U)*cos(T.y)-sin(T.y)*1.03)/1.83):L;
}
float ell(vec3 p, vec3 r){ float a=length(p/r), b=length(p/(r*r)); return a*(a-1.)/b; }
float smin(float a,float b,float k){ float h=max(k-abs(a-b),0.)/k; return min(a,b)-h*h*k*.25; }
float cap(vec3 p, vec3 a, vec3 b, float r){ vec3 q=p-a,c=b-a; return length(q-c*clamp(dot(q,c)/dot(c,c),0.,1.))-r; }
float box(vec3 p, vec3 b, float r){ vec3 q=abs(p)-b+r; return length(max(q,0.))+min(max(q.x,max(q.y,q.z)),0.)-r; }
float cylz(vec3 p, float r, float h, float k){ vec2 d=vec2(length(p.xy)-r+k,abs(p.z)-h+k); return min(max(d.x,d.y),0.)+length(max(d,0.))-k; }
float poly(vec2 p){ p.x=32.+abs(p.x-32.); float d=1e6, s=1.; for(int i=1;i<7;i++){ vec2 e=V[i-1]-V[i],w=p-V[i],b=w-e*clamp(dot(w,e)/dot(e,e),0.,1.); d=min(d,dot(b,b)); bvec3 c=bvec3(p.y>=V[i].y,p.y<V[i-1].y,e.x*w.y>e.y*w.x); if(all(c)||all(not(c))) s=-s; } return s*sqrt(d); }
vec2 face(vec3 p){ return vec2(p.x/U+32., 32.5-(p.y-.10)/U); }
mat2 rot(float a){ float c=cos(a),s=sin(a); return mat2(c,-s,s,c); }
mat3 head(vec2 T){ mat2 a=rot(T.y), b=rot(T.x); mat3 m; for(int i=0;i<3;i++){ vec3 p=vec3(i==0,i==1,i==2); p.yz=a*p.yz; p.xz=b*p.xz; m[i]=p; } return m; }
// The hose is nine short tubes along a curve through (.24,-.52,.96) and (1.18,-1.75,.1), pulled towards (1.12,-.62,.98). They are written out, because a loop makes the whole figure take a third longer. n is c divided by its own square.
float seg(vec3 q, vec3 c, vec3 n){ q-=c*clamp(dot(q,n),0.,1.); return dot(q,q); }
float hose(vec3 p){ float d=1e6; d=min(d,seg(p-vec3(.24,-.52,.96),vec3(.1854,-.0349,-.0067),vec3(5.2014,-.98,-.187))); d=min(d,seg(p-vec3(.4254,-.5549,.9533),vec3(.1652,-.0604,-.0289),vec3(5.2002,-1.9005,-.9094))); d=min(d,seg(p-vec3(.5906,-.6153,.9244),vec3(.1449,-.0858,-.0511),vec3(4.6782,-2.7695,-1.6497))); d=min(d,seg(p-vec3(.7356,-.7011,.8733),vec3(.1247,-.1112,-.0733),vec3(3.7446,-3.3405,-2.2023))); d=min(d,seg(p-vec3(.8602,-.8123,.8),vec3(.1044,-.1367,-.0956),vec3(2.6976,-3.5299,-2.468))); d=min(d,seg(p-vec3(.9647,-.949,.7044),vec3(.0842,-.1621,-.1178),vec3(1.7825,-3.4316,-2.4933))); d=min(d,seg(p-vec3(1.0489,-1.1111,.5867),vec3(.064,-.1875,-.14),vec3(1.0865,-3.1862,-2.3786))); d=min(d,seg(p-vec3(1.1128,-1.2986,.4467),vec3(.0437,-.213,-.1622),vec3(.594,-2.8943,-2.2047))); d=min(d,seg(p-vec3(1.1565,-1.5116,.2844),vec3(.0235,-.2384,-.1844),vec3(.2566,-2.6082,-2.0179))); return (sqrt(d)-.072)*.95; }
float dist(vec3 p, vec3 b){ return length(max(abs(p)-b,0.)); }
// w is the place, and p the same place as the head sees it. x: distance, y: material. 1 hood, 2 skin, 3 mask, 4 skirt, 5 regulator, 6 hose, 7 suit, 8 strap, 9 purge
// The figure has five groups of parts, and each has a simple body around it. A group counts only where its body is nearer than what is found already, and the first bound is a little more than the nearest body. So most places ask one group or two.
vec2 map(vec3 w, vec3 p){
  // Beside the mask the bend stays as it is at the edge. If it went on, a ray would step through the glass of a turned head.
  vec3 m=vec3(abs(p.x),p.yz); float qx=min(m.x,.78), bend=.98-.50*qx*qx; vec2 sl=vec2(abs(p.z-bend)-.10,abs(p.z-(.70-.42*qx*qx))-.24);
  float head=(length(p/vec3(.89,1.12,.99))-1.)*.89, mask=(length(vec2(length(max(abs(p.xy-vec2(0,.10))-vec2(.7772,.469),0.)),max(min(sl.x,sl.y),0.)))-.10)*.8, air=dist(p-vec3(0,-.70,.86),vec3(.37,.44,.36)), pipe=dist(m-vec3(.71,-1.135,.54),vec3(.56,.72,.54))*.95, body=min(dist(w-vec3(0,-1.1,-.2),vec3(.67,.95,.67)),length((w-vec3(0,-2.35,-.25))/vec3(2.12,1.14,1.))-1.);
  vec2 r=vec2(max(min(min(head,mask),min(min(air,pipe),body)),0.)+.3,0.);
  if(head<r.x){
    float hood=max(ell(p,vec3(.83,1.06,.93)),-ell(p-vec3(0,-.20,1.0),vec3(.60,.64,.90))), skin=smin(ell(p,vec3(.76,.98,.86)),ell(p-vec3(0,-.50,.20),vec3(.50,.50,.62)),.2), st=max(ell(p,vec3(.875,1.10,.97)),max(abs(p.y-.12)-.085,p.z-.55));
    if(hood<r.x) r=vec2(hood,1.); if(skin<r.x) r=vec2(skin,2.); if(st<r.x) r=vec2(st,8.);
  }
  if(mask<r.x){ float d2=poly(face(p))*U; vec2 e=vec2(d2,sl.x); float g=(min(max(e.x,e.y),0.)+length(max(e,0.))-.015)*.8; if(g<r.x) r=vec2(g,3.);
    e=vec2(d2+.075,sl.y); g=(min(max(e.x,e.y),0.)+length(max(e,0.))-.02)*.8; if(g<r.x) r=vec2(g,4.); }
  if(air<r.x){
    vec3 g=p-vec3(0,-.55,1.02); float reg=min(min(cylz(g,.285,.13,.05),box(g-vec3(0,-.27,-.05),vec3(.36,.085,.13),.05)),cap(g,vec3(0,0,-.1),vec3(0,.02,-.35),.13)), pur=cylz(g-vec3(0,0,.13),.17,.05,.02);
    if(reg<r.x) r=vec2(reg,5.); if(pur<r.x) r=vec2(pur,9.);
  }
  if(pipe<r.x){ float h=hose(m); if(h<r.x) r=vec2(h,6.); }
  if(body<r.x){
    float su=smin(cap(w,vec3(0,-.75,-.12),vec3(0,-1.7,-.2),.47),ell(w-vec3(0,-2.35,-.25),vec3(1.95,.95,.80)),.5), col=max(abs(length((w.xz+vec2(0,.15))*vec2(1.,1.05))-.52)-.05,abs(w.y+1.22-.12*w.z)-.10), bs=max(su-.055,max(abs(abs(w.x)-.66+.12*(w.y+2.))-.15,-w.z-.6));
    if(su<r.x) r=vec2(su,7.); if(col<r.x) r=vec2(col,8.); if(bs<r.x) r=vec2(bs,8.);
  }
  return r;
}
// Where a ray can meet the figure at all: from the first to the last of five simple bodies around its parts. Beside them a cell costs nothing.
const vec2 NONE = vec2(1e3,-1e3);
vec2 ball(vec3 o, vec3 d, vec3 r){ o/=r; d/=r; float a=dot(d,d), b=dot(o,d), k=b*b-a*(dot(o,o)-1.); return k<0.?NONE:(vec2(-1,1)*sqrt(max(k,0.))-b)/a; }
vec2 slab(vec3 o, vec3 d, vec3 b){ vec3 m=1./(d+1e-6), s=-o*m, k=abs(m)*b, x=s-k, y=s+k; vec2 r=vec2(max(max(x.x,x.y),x.z),min(min(y.x,y.y),y.z)); return r.x>r.y?NONE:r; }
vec2 both(vec2 a, vec2 b){ return vec2(min(a.x,b.x),max(a.y,b.y)); }
const vec3 EYE = vec3(0,-.28,5.6);
vec2 span(vec3 d, mat3 M){
  vec3 o=M*EYE, e=M*d; vec2 r=both(ball(EYE-vec3(0,-2.35,-.25),d,vec3(2.12,1.14,1.)),slab(EYE-vec3(0,-1.1,-.2),d,vec3(.67,.95,.67)));
  return both(r,both(ball(o,e,vec3(.92,1.16,1.02)),both(slab(o-vec3(0,-.15,.82),e,vec3(.81,.82,.42)),slab(o-vec3(0,-1.135,.54),e,vec3(1.27,.73,.55)))));
}
void main(){
  vec2 c=floor(gl_FragCoord.xy); float cols=max(crew,1.), lanes=max(rows,1.); W=R.x/cols; P=R.y/lanes; H=P-tail; float col=floor(c.x/W), row=c.y-R.y, up=row<0.?floor(c.y/P):mod(row,lanes); n=cols*lanes; O=uvec4(0);
  if(row<0.){ c.y-=up*P; if(lanes>1.&&c.y<tail) return; }
  float who=col+(lanes-1.-up)*cols, wide=0., side=0.; vec2 foot=vec2((col+at.x)*W,tail+at.y*H), uv; T=turn; if(crew>0.) T=aim(who,vec2(foot.x,foot.y+H*.16+up*P));
  // Below a ragged edge each column repeats one sample, so the figure falls apart into lines. Above the figure there is one more row for these samples, and one that says where the lines of each column end, in eighths of a cell, and if it is a run.
  if(row>=0.){ float id=floor(c.x/2.), band=floor(id/5.); bool runs; uv.x=(id*2.+1.-foot.x)/H*2./zoom; uv.y=edge(id,band,uv.x,mix(hash(vec2(id,1.)),hash(vec2(band,2.)),.8),runs); if(row>=lanes){ O=uvec4(uint(clamp(ceil((uv.y*.5*H*zoom+foot.y-.5)*8.),0.,65535.)),uint(runs),0,0); return; } }
  else {
    // The sample of a coarse square of 6 by 6 cells lies between two cells.
    c=floor(c); uv=(c+(coarse(floor(c/24.),foot)>5.?0.:.5)-foot)/H*2./zoom;
    // What is lines anyway needs no figure.
    if(low>=0.&&uv.y<min(lift(uv.x,0.,low),lift(uv.x,1.,low))-20./H/zoom) return;
    side=c.x<foot.x?-1.:1.; if(cols<2.||col+side<0.||col+side>=cols) side=0.; wide=W/H*2./zoom;
  }
  vec3 r1=normalize(vec3(uv*.40,-1.)), rd=r1, r2=r1, w, e=vec3(0), g=vec3(0), p=vec3(0); mat3 A=head(T), M=A, M2=A; vec2 s=span(rd,M), s2=NONE, h; float t=max(s.x,3.4), far=s.y, best=0., ao=1.; int id=0, part=0, k=0;
  if(side!=0.){ M2=head(aim(who+side,vec2(foot.x+side*W,foot.y+H*.16+up*P))); r2=normalize(vec3((uv.x-side*wide)*.40,uv.y*.40,-1.)); s2=span(r2,M2); }
  if(s.x>s.y){ if(s2.x>s2.y) return; part=1; t=s2.x; far=s2.y; M=M2; rd=r2; }
  bool other=part==1;
  // part 0 goes along the ray, and part 1 along the one to the neighbour, whose hose reaches over. Part 2 feels around the place that was found, for its slope and for its shade. All of them ask map() at one place only, because some compilers write its whole text out for each place that calls it.
  for(int i=0;i<most;i++){
    w=part<2?EYE+rd*t:p+e; h=map(w,M*w);
    if(part<2){
      bool hit=h.x<.0022; k++; if(!hit){ t+=h.x; if(t<=far&&k<72) continue; }
      if(hit){ id=int(h.y+.5); best=t; p=w; other=part==1; }
      if(part==0&&s2.x<s2.y&&(id==0||s2.x<best)){ part=1; k=0; t=s2.x; far=id>0?min(s2.y,best):s2.y; M=M2; rd=r2; continue; }
      if(id==0) return;
      if(other){ M=M2; rd=r2; } else { M=A; rd=r1; }
      vec3 q=M*p; if(id==3&&abs(q.z-(.98-.50*q.x*q.x)-.10)<.045){ vec2 f=face(q)/64.; O=uvec4(uint(f.x*65535.+.5),(uint(f.y*4095.+.5)<<4)|(uint(1.+(other?side:0.))<<2)|3u,0,0); return; }
      part=2; k=0; e=vec3(.004,0,0); continue;
    }
    if(k==6){ ao=clamp(h.x/.12,0.,1.)*.6+.4; break; }
    g+=e*h.x; k++; e=vec3(k<2,k>1&&k<4,k>3&&k<6)*(k%2==0?.004:-.004); if(k==6){ g=normalize(g); if(id==3||id==4||id==6||id==9) break; e=g*.12; }
  }
  vec3 q=M*p, L=normalize(vec3(-.55,.75,.75)), B=normalize(vec3(.95,.25,-.35)), Hh=normalize(L-rd); if(k<6) g=normalize(g);
  float dif=max(dot(g,L),0.), rim=pow(max(dot(g,B),0.),1.4)*.9, fr=pow(1.-max(dot(g,-rd),0.),3.), sp=pow(max(dot(g,Hh),0.),28.), l=0.; uint kind=1u;
  if(id==3){ kind=2u; l=.25+dif*.6; }
  else if(id==1) l=(.10+.42*dif)*ao+rim*.75+sp*.55+fr*.10;
  else if(id==2) l=(.30+.80*dif)*ao+rim*.3;
  else if(id==4) l=.05+.16*dif+rim*.3+sp*.4;
  else if(id==5) l=(.12+.55*dif)*ao+rim*.6+sp*.8;
  else if(id==9){ l=(.35+.7*dif); float ring=length(q.xy-vec2(0,-.55)); if(abs(ring-.12)<.018) l=.0; }
  else if(id==6){ float rib=step(.5,fract((q.y*1.6+abs(q.x)*1.1)*9.)); l=(.10+.5*dif)*mix(.45,1.,rib)+rim*.7+sp*.3; }
  else if(id==7){ l=(.07+.34*dif)*ao+rim*.8+sp*.25; if(abs(p.x)<.012) l=0.; }
  else l=(.22+.62*dif)*ao+rim*.5;
  if(kind==1u) l=smoothstep(.06,.86,clamp(l,0.,1.)); O=uvec4(uint(l*65535.+.5),kind,0,0);
}`;
const PRINT = HEAD + `uniform vec3 hush; uniform float cascade, slip, seed, open, run, reach, fall, stop, cover, only, paper; uniform sampler2D S; uniform usampler2D F; out vec4 O;
const vec3 INK=vec3(.0314,.0431,.0510), CARBON=vec3(.2275,.2549,.2784), FLAME=vec3(1.,.4706,.2235);
float bayer(vec2 p){ ivec2 q=ivec2(p)&7; int x=q.x^q.y, y=q.y, v=((x&1)<<5)|((y&1)<<4)|(((x>>1)&1)<<3)|(((y>>1)&1)<<2)|(((x>>2)&1)<<1)|((y>>2)&1); return (float(v)+.5)/64.; }
// Words lie here, so the print is carbon. The change has a ragged edge, column by column.
float ragged(float most, float k, float n){ float h=hash(vec2(k,n)); return floor(most*h*h); }
bool quiet(vec2 c){ float k=floor(c.x/2.); return hush.y>0.&&c.x<hush.z&&c.y>=hush.x-(hush.x>0.?ragged(9.,k,9.):0.)&&c.y<hush.y+ragged(14.,k,6.); }
// One sample of the figure as a dot: a is the threshold between white and ink.
vec4 dye(uvec2 v, float a, float who){
  uint kind=v.y&3u; if(kind==0u) return vec4(0); float l=float(v.x)/65535.; if(kind==1u) return vec4(l>a?vec3(1):INK,1.);
  if(kind==3u){
    vec2 uv=vec2((who+float((v.y>>2)&3u)-1.+l)/n,float(v.y>>4)/4095.);
    // A pair of signs shares one texture. Only the right lens falls away in columns and rises again.
    if(cascade>=0.){
      float t=cascade;
      if(t>0.&&t<1.&&uv.x>.4){
        t=clamp(1.26*t-.26*hash(vec2(floor(uv.x*50.),seed)),0.,1.);
        float down=1.-abs(2.*t-1.);
        uv.y-=.5*down*down;
      }
      uv.x=(uv.x+step(.5,t))*.5;
    }
    l=textureLod(S,uv,0.).r>.5?0.:1.;
  }else l=l>a?1.:0.;
  return vec4((l>.5)==(paper>.5)?INK:FLAME,1.);
}
void main(){
  vec2 c=floor(gl_FragCoord.xy); float cols=max(crew,1.), lanes=max(rows,1.); W=R.x/cols; P=R.y/lanes; H=P-tail; float col=floor(c.x/W), up=floor(c.y/P); n=cols*lanes; c.y-=up*P; O=vec4(0); if(lanes>1.&&c.y<tail) return;
  float who=col+(lanes-1.-up)*cols; vec2 foot=vec2((col+at.x)*W,tail+at.y*H);
  if(slip>0.){ float r=floor(c.y/13.); c.x=clamp(c.x+floor(step(.55,hash(vec2(r,seed)))*(hash(vec2(seed,r))-.5)*slip*70.),0.,R.x-1.); }
  if(melt>=0.){
    ivec2 place=ivec2(int(c.x),int(R.y+up)); uvec2 end=texelFetch(F,place+ivec2(0,int(lanes)),0).xy; float L=float(end.x)/8.; bool runs=end.y>0u;
    if(c.y<L){
      if(only==1.) return; uvec2 v=texelFetch(F,place,0).xy; if((v.y&3u)==0u) return; float id=floor(c.x/2.), band=floor(id/5.), r1=hash(vec2(id,1.)), r2=hash(vec2(band,2.));
      float far=clamp(reach*1.7-.7*r2,0.,1.)*(.30+.70*mix(r1,r2,.5)), gone=clamp(fall*1.6-.6*r2,0.,1.), gap=fract((c.y+run*(.4+r2))/(30.+90.*r1));
      if((!runs&&only<1.5&&mix(hash(vec2(id,7.)),hash(vec2(floor(id/3.),8.)),.5)<.5*smoothstep(.3,.9,melt))||c.y<tail*(1.-far)||(gone>0.&&c.y>mix(L+.5,0.,gone))||(gap<.06&&only<1.5&&!runs)||(only>1.5&&((!runs&&hash(vec2(band,9.))>cover)||c.y<stop+stop*.22*r1*r1))) return;
      vec4 x=dye(v,.10+.80*mix(hash(vec2(band,4.)),hash(vec2(id,4.)),.42),who); if(x.r<.1&&(only>1.5||c.y<tail)) return;
      O=x.r>.1&&quiet(c)?vec4(CARBON,1.):x; return;
    }
  }
  if(only>1.5) return;
  float k=1.; vec2 s=c; if(blocks>.5||open<1.){ vec2 blk=floor(c/24.); k=coarse(blk,foot); if(open<1.) k=max(k,exp2(floor((1.-clamp(open*1.7-hash(blk)*.7,0.,1.))*4.5))); if(k>1.) s=floor((floor(c/k)+.5)*k); }
  s.y+=up*P; O=dye(texelFetch(F,ivec2(clamp(s,vec2(0),R-1.)+.01),0).xy,bayer(c),who); if(O.a>.5&&O.r>.1&&quiet(c)) O.rgb=CARBON;
}`;
/** Gives a canvas the cells that W by H needs. A cell is a whole number of screen pixels, or the dots get thick and thin columns at 125% and 150%. */
export function cells(canvas, W, H) {
  const px = devicePixelRatio || 1, cell = Math.max(1, Math.round((innerWidth < 700 ? 2 : 3) * px)) / px, width = Math.max(1, Math.ceil(W / cell)), height = Math.max(1, Math.ceil(H / cell));
  canvas.style.width = `${width * cell}px`; canvas.style.height = `${height * cell}px`; return { cell, width, height };
}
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
/** The next diver on a page has the same programs. If it waits for those of the one before, it gets them from the browser and nobody builds them twice. */
let before = Promise.resolve();
const NUMBERS = { zoom: 1.3, cascade: -1, slip: 0, seed: 1, open: 1, blocks: 1, melt: 0, run: 0, tail: 0, reach: .2, fall: 0, bleed: 0, stop: 0, cover: 1, only: 0, crew: 0, rows: 1, paper: 0 };
/** ready() is called when drawings appear, also after the browser has taken the graphics away and given them back, and ready(false) if they never will. Until then draw() only remembers what it was asked for. */
export function diver(canvas, ready) {
  const gl = canvas.getContext('webgl2', { alpha: true, premultipliedAlpha: false, antialias: false, preserveDrawingBuffer: true });
  if (!gl) return null;
  let march, print, sheet, signs, last, signWidth, low = 0, turn = 0;
  // Keep separate snapshots: a lines-only pass can leave a different pose in the body.
  const shape = {}, body = {}, strands = {}, numbers = {};
  const changed = (saved) => { for (const k in shape) if (shape[k] !== saved[k]) return true; return false; };
  const names = (p) => Object.fromEntries(['R', 'at', 'turn', 'hush', 'look', 'low', 'most', 'S', 'F', ...Object.keys(NUMBERS)].map((n) => [n, gl.getUniformLocation(p, n)]));
  /** What the first program notes for the second one: whole numbers, a row of cells for each row of the picture, and above them the rows for the lines. */
  const table = () => { const t = gl.createTexture(), f = gl.createFramebuffer(); gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, t); for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.NEAREST], [gl.TEXTURE_MAG_FILTER, gl.NEAREST], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v); sheet = { f }; room(1, 1); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, t, 0); };
  const room = (width, height) => {
    if (sheet.width !== width || sheet.height !== height) {
      sheet.width = width; sheet.height = height; body.width = strands.width = undefined;
      gl.activeTexture(gl.TEXTURE1); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RG16UI, width, height, 0, gl.RG_INTEGER, gl.UNSIGNED_SHORT, null); gl.activeTexture(gl.TEXTURE0);
    }
    gl.bindFramebuffer(gl.FRAMEBUFFER, sheet.f);
  };
  const make = async () => {
    const mine = ++turn, first = before; let free; before = new Promise((r) => { free = r; }); one.ready = false; await first;
    if (mine !== turn || gl.isContextLost()) return free();
    build(gl, [FIGURE, PRINT], (made) => {
      free(); if (mine !== turn || made === undefined) return; if (!made) return ready?.(false);
      [march, print] = made.map((p) => {
        const u = names(p);
        return { p, u, sent: {}, floats: Object.keys(NUMBERS).filter((k) => u[k]) };
      });
      gl.bindVertexArray(gl.createVertexArray()); gl.useProgram(print.p); gl.uniform1i(print.u.S, 0); gl.uniform1i(print.u.F, 1); gl.useProgram(march.p); gl.uniform1i(march.u.most, 160);
      table(); signWidth = undefined;
      gl.bindTexture(gl.TEXTURE_2D, gl.createTexture()); for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
      one.ready = true; sign(signs); paint(last ?? { width: 1, height: 1, at: [9, 9] }); ready?.();  // without a picture one empty dot is drawn, because some computers finish a program only when it draws for the first time
    });
  };
  const pad = document.createElement('canvas'), x = pad.getContext('2d');
  /** The mask shows the prompt, and the geometry of a project or, with no geometry, the line of the family. A function draws the eye itself, white on the 64 by 64 grid of the mask. A crew takes a list. */
  const sign = (d) => {
    signs = d; if (!one.ready) return;
    const list = Array.isArray(d) ? d : [d], width = 256 * list.length;
    if (pad.height !== 256) pad.height = 256;
    if (pad.width !== width || !x.reset) pad.width = width; else x.reset();
    x.fillStyle = '#000'; x.fillRect(0, 0, pad.width, 256); x.strokeStyle = '#fff'; x.lineCap = 'square'; x.lineJoin = 'miter'; x.miterLimit = 10;
    list.forEach((g, i) => { x.setTransform(4, 0, 0, 4, 256 * i, 0); x.lineWidth = 3.5; x.stroke(new Path2D('M12 24l7 7-7 7')); if (typeof g === 'function') g(x); else if (g) { x.translate(29, 19); x.scale(.76, .76); x.lineWidth = 3.1; x.stroke(new Path2D(g)); } else x.stroke(new Path2D('M32 38h13')); });
    if (signWidth === width) gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, gl.RGBA, gl.UNSIGNED_BYTE, pad);
    else { gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, pad); signWidth = width; }
  };
  const fine = (v) => Math.round(v * 4096) / 4096, centre = [.5, .6], zero = [0, 0, 0], silent = [0, 0];
  const set = ({ p, u, sent, floats }, hush) => {
    gl.useProgram(p);
    const { width, height, yaw, pitch, ax, ay, lx, ly, weight } = shape;
    if (sent.width !== width || sent.height !== height) gl.uniform2f(u.R, sent.width = width, sent.height = height);
    if (u.turn && (sent.yaw !== yaw || sent.pitch !== pitch)) gl.uniform2f(u.turn, sent.yaw = yaw, sent.pitch = pitch);
    if (sent.ax !== ax || sent.ay !== ay) gl.uniform2f(u.at, sent.ax = ax, sent.ay = ay);
    if (u.look && (sent.lx !== lx || sent.ly !== ly || sent.weight !== weight)) gl.uniform3f(u.look, sent.lx = lx, sent.ly = ly, sent.weight = weight);
    if (u.hush) {
      const end = hush[2] ?? 1e6;
      if (sent.from !== hush[0] || sent.to !== hush[1] || sent.end !== end) gl.uniform3f(u.hush, sent.from = hush[0], sent.to = hush[1], sent.end = end);
    }
    for (const k of floats) if (sent[k] !== numbers[k]) gl.uniform1f(u[k], sent[k] = numbers[k]);
  };
  /**
   * width, height: cells. at: where the diver stands, in shares from the lower left. zoom, yaw, pitch: the pose.
   * melt: how much of the figure is lines, 0 at rest to 1, or -1 for a whole body. run: how far the gaps in the lines have run. tail: cells under the frame where only lines hang, reach: how much of it they fill, and fall: how far they have let go and run off, 0 to 1.
   * only: 1 for the figure without lines, 2 for lines alone, to lay them over words. cover: the share of the lines in that second print, and stop: the row where they end.
   * bleed: the share of the lines that run from the mask itself, also at rest.
   * crew: how many divers stand in a row, and rows: how many rows; look: [x, y, 0 to 1], the cell they look at. paper: 1 to print on Flame.
   * hush: [from, to, end], rows that print in carbon because words lie on them, and the column where the words end.
   * slip: 1 to 0 while rows slide. open: 0 to 1 while it arrives. blocks: 0 for an even print.
   * cascade: with sign([old, next]) on a single diver, 0 to 1 drops the old mark and raises the new one.
   */
  const draw = (o = {}) => { last = o; if (one.ready) paint(o); };
  const paint = (o) => {
    const { width = canvas.width, height = canvas.height, at = centre, yaw = .2, pitch = .02, look = zero, hush = silent } = o;
    if (canvas.width !== width) canvas.width = width;
    if (canvas.height !== height) canvas.height = height;
    for (const k in NUMBERS) { const value = o[k]; numbers[k] = value === undefined ? NUMBERS[k] : value; }
    shape.width = width; shape.height = height; shape.ax = at[0]; shape.ay = at[1];
    // Ignore turns smaller than a fortieth of a cell, including the last steps of an easing curve.
    shape.yaw = fine(yaw); shape.pitch = fine(pitch);
    shape.lx = Math.round(look[0] * 4) / 4; shape.ly = Math.round(look[1] * 4) / 4; shape.weight = fine(look[2]);
    shape.zoom = numbers.zoom; shape.tail = numbers.tail; shape.crew = numbers.crew; shape.rows = numbers.rows; shape.blocks = numbers.blocks > .5;
    // The figure and the start of its lines stay as they are until something changes that they depend on. Where the lines begin at this melt, the figure is not needed, and when they draw back it is made again with some room.
    const { melt, bleed, rows } = numbers, whole = numbers.only < 1.5 && (changed(body) || melt < low);
    const lines = melt >= 0 && (strands.melt !== melt || strands.bleed !== bleed || changed(strands));
    if (whole || lines) {
      set(march, hush);
      room(width, height + 2 * rows);
      if (whole) { low = melt < 0 ? -1 : Math.max(0, melt - .06); Object.assign(body, shape); }
      if (lines) { Object.assign(strands, shape); strands.melt = melt; strands.bleed = bleed; }
      if (march.sent.low !== low) gl.uniform1f(march.u.low, march.sent.low = low);
      const from = whole ? 0 : height; gl.viewport(0, from, width, (lines ? height + 2 * rows : height) - from); gl.drawArrays(gl.TRIANGLES, 0, 3); gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    }
    set(print, hush); gl.viewport(0, 0, width, height); gl.drawArrays(gl.TRIANGLES, 0, 3);
  };
  const one = { draw, sign, ready: false };
  // A phone can take the graphics away from a page in the background. When it gives them back, the picture is made again.
  canvas.addEventListener('webglcontextlost', (e) => { e.preventDefault(); turn += 1; one.ready = false; }); canvas.addEventListener('webglcontextrestored', make);
  make(); return one;
}
