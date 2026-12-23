// An agent is a small planet, the look he picked (design/2026-12-22-see-talk-assign/the-chat): its colour says the project,
// its kind of planet the agent, and the CEO alone has a ring. orb() is a planet's place in the page's text; planets() paints
// those the page shows. A picture is painted once and kept: a page drawn anew takes it over as it is, so a read of the board
// paints nothing. The ones at work turn slowly, painted only as often as their ground moves half a pixel.
import {esc} from "./model.js";

const TAU = Math.PI * 2;
// n: its ground in the shader; dh: its second colour, in steps of hue; lean: how its axis leans, nod: towards us (degrees);
// at: where it stands still (radians); turn: seconds for one turn.
const KIND = new Map(Object.entries({
  ceo: {n: 0, dh: 18, lean: -35, nod: 21, at: 0, turn: 30},             // a giant with a ring
  publisher: {n: 1, dh: -26, lean: -13, nod: 7, at: -.25, turn: 30},    // belts of cloud and one great storm
  finder: {n: 2, dh: 44, lean: -18, nod: 14, at: 3.4, turn: 32},        // seas, coasts and weather
  architect: {n: 3, dh: -24, lean: 14, nod: 10, at: 2.59, turn: 34},    // pale ice, drawn all over with long lines
  tester: {n: 4, dh: 20, lean: 8, nod: 6, at: .3, turn: 32},            // craters
  researcher: {n: 5, dh: 26, lean: -24, nod: 27, at: 3.25, turn: 32},   // a white pole and a canyon
  scribe: {n: 6, dh: -30, lean: -26, nod: 12, at: .72, turn: 28},       // smooth and deep, with thin strokes of cloud
  builder: {n: 7, dh: 30, lean: -10, nod: 12, at: .4, turn: 17},        // a dark crust, light in its cracks
  reviewer: {n: 8, dh: -20, lean: -16, nod: 8, at: .62, turn: 19},      // one half dark, one half light
}));
const LIKE = new Map(Object.entries({"client-finder": "finder", poster: "publisher", watch: "tester", checker: "tester", courier: "architect", worker: "builder"}));
const OTHERS = ["architect", "tester", "finder", "publisher", "researcher", "scribe"];  // for an agent nobody drew for, by its name
// A name as a number, the same every time. Its two constants were searched for: with them each project he saw in the picture
// he picked has, from its name alone, the colour it had there, within 4 degrees; every other name gets a colour as well.
const sum = name => [...name].reduce((n, ch) => (n * 30767 + ch.codePointAt(0)) % 99991, 22709);
export const hue = project => sum(project) % 360;
export function kind(name) {  // null is the CEO; an agent that is merely called so has no ring
  const like = LIKE.get(name) ?? name;
  return name === null ? "ceo" : like !== "ceo" && KIND.has(like) ? like : OTHERS[sum(name) % OTHERS.length];
}

// The place of one planet, size points wide without its ring; works: it turns; says: what a screen reader is told, else nothing; asks: told
// instead that this agent waits for him, by the thin ring too (place.css), which is no part of the picture: nothing is painted when it comes or goes.
export const orb = (project, name, size, works = false, says = "", asks = "") => `<span class="orb${asks ? " waits" : ""}" style="--d:${size}px" data-orb="${
  esc(JSON.stringify([project, name, size, works]))}" ${asks || says ? `role="img" aria-label="${esc(asks || says)}"` : 'aria-hidden="true"'}></span>`;

// The shader, as he approved it. V: the canvas in pixels, the kind's n, how much detail its size shows (0 to 1), the disc's radius
// in pixels; M: from the screen to the ground; C: the project's colours. One sun, from the upper left.
const VERT = 'attribute vec2 a;void main(){gl_Position=vec4(a,0.,1.);}';
const FRAG = `precision highp float;
uniform vec4 V;uniform mat3 M;uniform vec3 C[8];
#define PX V.x
#define KN V.y
#define LOD V.z
#define deep C[0]
#define mid C[1]
#define lite C[2]
#define pale C[3]
#define acc C[4]
#define night C[5]
#define air C[6]
#define halo C[7]
const vec3 SUN=vec3(-.56,.55,.62);
float O;
float sm(float a,float b,float x){return smoothstep(a,b,x);}
float ha(vec3 p){p=fract(p*.3183099+vec3(.71,.113,.419));p*=17.;return fract(p.x*p.y*p.z*(p.x+p.y+p.z));}
float vn(vec3 x){vec3 i=floor(x),f=fract(x);f=f*f*f*(f*(f*6.-15.)+10.);vec2 e=vec2(0.,1.);
return mix(mix(mix(ha(i),ha(i+e.yxx),f.x),mix(ha(i+e.xyx),ha(i+e.yyx),f.x),f.y),mix(mix(ha(i+e.xxy),ha(i+e.yxy),f.x),mix(ha(i+e.xyy),ha(i+e.yyy),f.x),f.y),f.z);}
const mat3 R3=mat3(0.,.8,.6,-.8,.36,-.48,-.6,-.48,.64);
// cloud-like noise; detail finer than a pixel is left out
float fb(vec3 p,float o){float s=0.,a=.5,n=0.;for(int i=0;i<6;i++){float w=clamp(o-float(i),0.,1.);s+=a*w*vn(p);n+=a*w;p=R3*p*2.03+1.7;a*=.5;}return s/n;}
float crater(vec3 q,vec3 c,float r){float x=distance(q,normalize(c))/r;return x>1.7?0.:r*(x<1.?max(x*x-1.,-.62):0.)+r*.42*exp(-pow((x-1.)*4.2,2.));}
float pits(vec3 q,float s,float big){vec3 p=q*s,i=floor(p);float h=0.;for(int a=-1;a<2;a++)for(int b=-1;b<2;b++)for(int c=-1;c<2;c++){vec3 g=i+vec3(a,b,c);
float u=ha(g+.5);if(u<.58)continue;
vec3 o=vec3(ha(g+7.1),ha(g+3.7),ha(g+11.3));vec3 m=g+.2+.6*o;float w=.13+4.2*(u-.58)*(u-.58),x=distance(p,m)/(big*w);
if(x<1.7)h+=w*((x<1.?max(x*x-1.,-.6):0.)+.36*exp(-pow((x-1.)*4.,2.)));}return h*big/s;}
// how far along the ground the nearest crack is; measured on the sphere, so no crack opens into a patch
vec3 site(vec3 i,vec3 g){return g+.15+.7*vec3(ha(i+g+1.3),ha(i+g+5.7),ha(i+g+9.1));}
float cracks(vec3 q){vec3 p=q*mix(1.75,2.5,LOD)+(fb(q*4.,O)-.5)*.5,i=floor(p),f=fract(p),s=vec3(0.);float a=9.,k=9.;
for(int x=-1;x<2;x++)for(int y=-1;y<2;y++)for(int z=-1;z<2;z++){vec3 v=site(i,vec3(x,y,z))-f;float d=dot(v,v);if(d<a){a=d;s=v;}}
for(int x=-1;x<2;x++)for(int y=-1;y<2;y++)for(int z=-1;z<2;z++){vec3 v=site(i,vec3(x,y,z))-f,n=v-s;float d=dot(n,n);if(d>1e-4){n/=sqrt(d);float t=dot(n,q);
k=min(k,dot(.5*(s+v),n)/sqrt(max(.03,1.-t*t)));}}return k*1.35;}
float land(vec3 q){return fb(q*1.35+vec3(3.1,7.4,1.2),min(O,4.2));}
float cloud(vec3 q){vec3 e=normalize(vec3(.30,.42,.85));float d=distance(q,e),a=2.6*exp(-d*3.4);vec3 u=q*cos(a)+cross(e,q)*sin(a)+e*dot(e,q)*(1.-cos(a));
vec3 w=u*vec3(1.7,3.1,1.7)+4.;w+=.9*vec3(vn(w*1.2),vn(w*1.2+5.),vn(w*1.2+9.));return sm(.55,.76,fb(w,O)+.13*exp(-d*d*9.)-.35*exp(-d*d*420.));}
float arc(vec3 j,vec3 n,float o,float w,float from){float d=abs(dot(j,n)-o),t=dot(j,normalize(cross(n,vec3(.2,.9,.4))));return sm(w,w*.3,d)*sm(from,from+.35,t);}
float arcs(vec3 q,float w){vec3 j=q+(vec3(vn(q*1.7),vn(q*1.7+4.),vn(q*1.7+8.))-.5)*.13;float l=0.,t=0.,f=sm(.15,.5,LOD);
for(int i=0;i<13;i++){float a=float(i);vec3 n=normalize(vec3(sin(a*2.4+.6)*.9,cos(a*2.4+.6)*.9,.55*sin(a*4.1+1.)));float k=ha(vec3(a,3.,7.)),v=i<7?1.:f*.8;
l=max(l,v*arc(j,n,(k-.5)*1.25,w*(i<4?1.25:.55+.4*k),i<4?-2.:-.9+.7*k));}return l;}
float canyon(vec3 q){float n=fb(q*6.+3.,O)-.5,x=dot(q,vec3(.93,.22,.17)),y=dot(q,vec3(-.24,.96,.10))+.06+.16*n+.12*sin(x*2.6+.5);float a=(x+.02)/.66,e=(x+.12)/.30;
return min(abs(y)/max(.02,1.-a*a),abs(y-.15-.1*x)/max(.02,.75*(1.-e*e)));}
// height of the ground
float H(vec3 q){
if(KN<1.5||KN==6.)return 0.;
if(KN==2.){float l=land(q);return .30*max(0.,l-.5)*fb(q*5.,O);}
if(KN==3.)return -.005*arcs(q,mix(.062,.019,LOD))+.020*fb(q*5.,O);
if(KN==4.){float h=crater(q,vec3(-.38,.30,.80),.34)+crater(q,vec3(.42,-.28,.84),.27)+crater(q,vec3(-.28,-.52,.76),.20)+crater(q,vec3(.40,.55,.70),.19)+crater(q,vec3(-.9,
-.1,.35),.26)+crater(q,vec3(.95,.25,-.1),.33)+crater(q,vec3(.3,.1,-.95),.4)+crater(q,vec3(-.5,.4,-.75),.3)+crater(q,vec3(-.4,-.6,-.7),.26);
return .46*h+LOD*.40*pits(q+3.,3.9,.55)+LOD*LOD*.36*pits(q+8.,9.,.5)+.045*fb(q*4.,O);}
if(KN==5.){float d=canyon(q);return -.050*sm(.095,.02,d)+.016*sm(.79,.85,q.y+.16*(fb(q*3.2,O)-.5))+.060*fb(q*3.4,O)*(1.-.75*sm(.76,.84,q.y));}
if(KN==7.){return .08*sm(0.,.30,cracks(q))+.045*fb(q*6.,O);}
return .03*fb(q*4.,O)+.5*crater(q,vec3(-.45,.35,.8),.20)+.5*crater(q,vec3(.55,-.3,.75),.24)+LOD*.32*pits(q+5.,6.,.6);}
// colour of the ground (OKLab); g: light of its own
vec3 paint(vec3 q,vec3 sun,out float g){g=0.;vec3 c;
if(KN==0.){float v=q.y+.03*(fb(q*vec3(2.,6.,2.),O)-.5),n=mix(4.6,8.,LOD),t=vn(vec3(v*n+3.3,2.,1.)),u=vn(vec3(v*n*2.7,7.,4.));c=mix(mid,lite,sm(.25,.75,t));
c=mix(c,acc,.45*sm(.55,.9,u));c=mix(c,pale,.5*sm(.16,.0,abs(v-.13)));return mix(c,mid,.55*sm(.72,.98,abs(v)));}
if(KN==1.){float lon=atan(q.x,q.z)+.42,du=lon*sqrt(1.-q.y*q.y)/.36,dv=(q.y+.30)/.19,r=sqrt(du*du+dv*dv),v=q.y+.085*exp(-r*r*.45)*clamp(dv*1.4,-1.,1.);
vec3 e=vec3(q.x*3.,q.y*7.,q.z*3.);float a=fb(e+2.,O),b=fb(e*1.7+vec3(a*2.6,a*.8,3.),O);v+=(b-.5)*mix(.10,.13,LOD);
float n=mix(3.1,4.4,LOD),t=.5+.5*sin(v*n*3.1416+.75),u=vn(vec3(v*n*3.4+1.,3.,5.));float k=fb(vec3(q.x*2.,v*26.,q.z*2.),O)-.5;t=sm(.12,.90,t+(u-.5)*.55+k*.35);
c=mix(mix(deep,mid,.62),mid,sm(0.,.35,t));c=mix(c,lite,sm(.25,.7,t));c=mix(c,pale,.72*sm(.62,1.,t));c=mix(c,acc,.5*sm(.5,.85,vn(vec3(v*3.+9.,1.,1.)))*(1.-t*.6));
c+=vec3((b-.5)*.10,0.,0.);
c=mix(c,pale,.75*sm(1.45,1.12,r)*sm(.8,1.05,r));float s=sm(1.04,.86,r);vec3 o=mix(deep,acc,.35+.35*sin(r*7.-atan(dv,du)*1.));return mix(c,o,s*.92);}
if(KN==2.){float l=land(q),k=sm(.497,.507,l);c=mix(deep,mid,sm(.28,.5,l)*.75);
c=mix(c,lite,.5*sm(.472,.5,l));
vec3 e=mix(mix(lite,acc,.22),mix(lite,pale,.6),sm(.5,.62,l+.14*(fb(q*6.,O)-.5)));c=mix(c,e,k);c=mix(c,pale,sm(.93,.97,abs(q.y)+.12*(fb(q*4.,O)-.5)));
c.x-=.09*cloud(q+sun*.035);return mix(c,pale,.95*cloud(q));}
if(KN==3.){float w=mix(.062,.019,LOD),l=arcs(q,w),m=fb(q*1.9+6.,O);c=mix(pale,lite,sm(.40,.68,m)*.75);
c=mix(c,acc,.16*sm(.5,.8,fb(q*4.+2.,O)));
c=mix(c,mix(lite,mid,.35),.42*arcs(q,w*3.)*LOD);return mix(c,mix(mid,deep,.25),l*.82);}
if(KN==4.){float m=fb(q*1.7+vec3(8.,2.,5.),O);c=mix(mix(mid,lite,.42),mix(deep,mid,.55),sm(.50,.62,m)*.8);c=mix(c,lite,.35*sm(.5,.8,fb(q*6.,O)));
vec3 y=normalize(vec3(.42,-.28,.84));float d=distance(q,y);vec3 z=normalize(q-y+1e-4);float ray=vn(z*7.+3.);
return mix(c,pale,(.50*sm(.50,.18,d)+.45*sm(.50,.85,ray)*sm(1.0,.25,d))*sm(.15,.24,d));}
if(KN==5.){float m=fb(q*vec3(1.6,2.4,1.6)+vec3(1.,5.,2.),O),d=canyon(q);c=mix(mid,acc,sm(.35,.65,fb(q*2.6+9.,O))*.75);c=mix(c,deep,sm(.50,.66,m)*.8);
c=mix(c,lite,.35*sm(.6,.85,fb(q*5.,O)));c=mix(c,mix(deep,night,.35),.9*sm(.090,.045,d));
float n=.16*(fb(q*3.2,O)-.5);c=mix(c,deep,.45*sm(.70,.79,q.y+n));c=mix(c,pale,sm(.80,.825,q.y+n));return mix(c,pale,sm(.90,.93,-q.y+n));}
if(KN==6.){float v=q.y+.04*(fb(q*2.,O)-.5);c=mix(mid,deep,sm(.15,.95,abs(v+.1)));c=mix(c,acc,.55*sm(.42,.0,abs(v-.12)));
c=mix(c,lite,.18*sm(.45,.75,vn(vec3(v*7.,1.,2.))));
float lon=atan(q.x,q.z),dk=length(vec2((lon-.35)*.95/.30,(q.y+.16)/.125));c=mix(c,deep,.75*sm(1.15,.55,dk));
float s=fb(vec3(q.x*1.3+q.y*1.1,q.y*mix(9.,19.,LOD),q.z*1.3),O),k=sm(.60,.76,s+.10*exp(-pow((q.y-.40)/.13,2.))+.09*exp(-pow((q.y+.36)/.10,2.))+.13*exp(-pow((dk-1.25)*3.2,
2.))*step(q.y,-.16)-.03);return mix(c,pale,.95*k);}
if(KN==7.){float k=cracks(q),w=mix(.26,.17,LOD)*(.35+1.1*sm(.35,.68,fb(q*1.6+2.,3.)));c=mix(mix(night,deep,.62),mix(deep,mid,.5),fb(q*4.,O));g=sm(w,w*.1,k);
c=mix(c,acc,sm(w*2.6,w*.4,k)*.8);c=mix(c,mix(lite,pale,.55*g),g);return c;}
float s=dot(q,vec3(.80,.18,-.12))+.42*(fb(q*2.4+3.,O)-.5),k=sm(-.035,.035,s);c=mix(mix(deep,mid,.30+.4*fb(q*5.,O)),mix(pale,lite,.55*sm(.4,.75,fb(q*4.+2.,O))),k);
return c;}
float wide(float r){return 1.24+(r-1.16)*1.4;}
float band(float r){r=wide(r);float d=.50*sm(1.24,1.30,r)*sm(1.42,1.40,r)+.95*sm(1.40,1.42,r)*sm(1.585,1.575,r)+.78*sm(1.615,1.625,r)*sm(1.76,1.745,r);
return LOD<.2?.9*sm(1.28,1.33,r)*sm(1.74,1.70,r):d*(1.-.25*LOD*vn(vec3(r*46.,1.,1.)));}
vec3 rgb(vec3 c){float l=c.x+.3963377774*c.y+.2158037573*c.z,m=c.x-.1055613458*c.y-.0638541728*c.z,s=c.x-.0894841775*c.y-1.291485548*c.z;l*=l*l;m*=m*m;s*=s*s;
return clamp(vec3(4.0767416621*l-3.3077115913*m+.2309699292*s,-1.2684380046*l+2.6097574011*m-.3413193965*s,-.0041960863*l-.7034186147*m+1.707614701*s),0.,1.);}
// what the sun makes of a colour; the night keeps the colour of the project
vec3 lit(vec3 c,float d){float ice=sm(.80,.97,c.x);vec3 n=vec3(night.x+(c.x-.6)*.30,mix(night.yz*1.12,c.yz,.35*(1.-ice)));c.yz*=1.+.42*d*(1.-d);c=mix(n,c,d);
c.yz+=halo.yz*ice*2.3*d*(1.-d)*(1.15-d);c.x+=.03*d*d;return c;}
vec4 body(vec2 p,float R){vec3 sun=normalize(SUN);
float ringed=KN==0.?1.:0.;
vec4 o=vec4(0.);                                  // premultiplied, linear
float r=length(p);vec3 ax=vec3(M[0][1],M[1][1],M[2][1]);vec3 rc=vec3(0.);float ra=0.,rz=-9.;
if(ringed>.5){float z=-(ax.x*p.x+ax.y*p.y)/ax.z;vec3 Q=vec3(p,z);float d=length(Q);ra=band(d);rz=z;float b=dot(Q,sun),sh=b<0.?sm(.90,1.03,length(Q-b*sun)):1.;
rc=mix(mix(mid,lite,.35+.30*LOD),mix(lite,pale,.45),sm(1.36,1.46,wide(d))-.6*sm(1.60,1.64,wide(d)));rc=mix(vec3(night.x+.12,mix(night.yz,rc.yz,.4)),rc,.16+.84*sh);
ra*=.94;}
float edge=sm(-1.,1.,(1.-r)*R);
if(r>=1.||edge<1.){float a=exp(-max(r-1.,0.)/.034)*.50*sm(-.35,.8,dot(p/max(r,1e-4),sun.xy)/length(sun.xy));
o=vec4(rgb(halo)*a,a);}
if(ra>0.&&(rz<0.||r>=1.)){o=vec4(mix(o.rgb,rgb(rc),ra),mix(o.a,1.,ra));}
if(r<1.){float z=sqrt(1.-r*r);vec3 n=vec3(p,z),q=M*n,L=M*sun;
float g;vec3 c=paint(q,L,g);
float h0=H(q),e=max(.010,1.3/R);vec3 t=normalize(cross(q,vec3(.31,.9,.22))),b=cross(q,t);float bump=mix(1.25,1.,LOD);
vec3 N=normalize(q-bump*((H(normalize(q+e*t))-h0)/e*t+(H(normalize(q+e*b))-h0)/e*b));
float geo=dot(n,sun),lam=dot(N,L);
float d=sm(-.16,.80,geo)*clamp(1.+1.15*(lam-geo),.30,1.45);
if(ringed>.5){float k=-dot(n,ax)/dot(sun,ax);if(k>0.){d*=1.-.62*band(length(n+k*sun));}}
vec3 f=lit(c,min(d,1.));f.x+=.05*max(0.,d-1.);f=mix(f,c,g*.85);float fr=pow(1.-z,3.);
f=mix(f,air,fr*.78*sm(-.25,.65,geo));f=mix(f,vec3(.52,halo.yz),fr*.38*sm(.1,-.5,geo));f.x+=.02*(1.-LOD)*d;
o=vec4(mix(o.rgb,rgb(f),edge),mix(o.a,1.,edge));}
if(ra>0.&&rz>=0.)o=vec4(mix(o.rgb,rgb(rc),ra),mix(o.a,1.,ra));
return o;}
void main(){vec2 at=gl_FragCoord.xy-.5*PX;float R=V.w;O=clamp(log2(R)-1.7,1.,6.);vec4 s=vec4(0.);
for(int i=0;i<3;i++)for(int j=0;j<3;j++)s+=body((at+(vec2(i,j)-1.)/3.)/R,R*3.);s/=9.;
float al=s.a;vec3 c=al>0.?s.rgb/al:vec3(0.);c=mix(12.92*c,1.055*pow(max(c,1e-5),vec3(1./2.4))-.055,step(.0031308,c));gl_FragColor=vec4(c*al,al);}`;

// A project's eight colours (OKLab), all of one hue. Its night leans to one violet sky for all, its light to one warm sun, so
// nothing turns grey or brown.
const lab = (L, C, h) => [L, C * Math.cos(h / 360 * TAU), C * Math.sin(h / 360 * TAU)];
const near = (a, b) => ((b - a + 540) % 360) - 180, bell = (d, w) => Math.exp(-(d * d) / (w * w));
function colours(h, dh) {
  const warm = bell(near(h, 52), 38), teal = bell(near(h, 180), 45), gold = bell(near(h, 97), 20), g = 1 - .34 * teal;
  const n = h + near(h, 288) * .24, s = h + near(h, 78) * .10, o = near(h, 97);
  const all = [lab(.475 + .165 * warm, (.135 + .015 * warm) * g, h - 6 * warm), lab(.65 + .085 * warm, (.155 + .005 * warm) * g, h),
    lab(.815 + .02 * warm, .095 * g, s), lab(.972, .016, s), lab(.70 + .06 * warm, .135 * g, h + dh * (dh > 0 ? 1 - .45 * warm : 1)),
    lab(.265 + .26 * warm, (.088 + .022 * warm) * g, n - 9 * warm), lab(.93, .045 * g, s), lab(.80, .105 * g, h)];
  // yellow turns to mustard as soon as it darkens: its depths go to honey instead, and its rim keeps a line against the light page
  const honey = [lab(.825, .143, 89 + o), lab(.842, .147, 96 + o), lab(.905, .112, 97 + o), lab(.980, .028, 95 + o),
    lab(dh > 0 ? .855 : .812, .142, (dh > 0 ? 95 : 81) + o), lab(.685, .125, 65 + o), lab(.925, .085, 96 + o), lab(.80, .125, 82 + o)];
  return gold > .02 ? all.map((c, i) => c.map((v, j) => v + (honey[i][j] - v) * gold)) : all;
}

// The graphics chip's one canvas, never on the page; gl stays null where there is none, or where it cannot run the shader.
let gl = null, box = null, at = null;
function wake() {
  box = document.createElement("canvas");
  box.width = box.height = 1;  // it grows to the largest planet painted
  gl = box.getContext("webgl", {alpha: true, premultipliedAlpha: true, antialias: false, preserveDrawingBuffer: true});
  if (!gl) return false;
  const program = gl.createProgram();
  for (const [type, source] of [[gl.VERTEX_SHADER, VERT], [gl.FRAGMENT_SHADER, FRAG]]) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source); gl.compileShader(shader); gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) { gl = null; return false; }
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const corner = gl.getAttribLocation(program, "a");
  gl.enableVertexAttribArray(corner); gl.vertexAttribPointer(corner, 2, gl.FLOAT, false, 0, 0);
  at = Object.fromEntries(["V", "M", "C"].map(name => [name, gl.getUniformLocation(program, name)]));
  return true;
}

// The planets the page has shown, by their data-orb: {works, size, of: its kind, tones, spin: how far it has turned, sheets: its
// pictures, one for each place}. Those of one project, name and size that work are one planet, painted once however often it shows.
const worlds = new Map();
let scale = 1, clock = 0, quiet = null;
const pad = size => Math.ceil(size * .25);  // room around the disc for its air and its ring, in whole points
function sheet({size}) {
  const one = document.createElement("canvas"), wide = size + 2 * pad(size);
  one.width = one.height = Math.round(wide * scale);
  one.style.cssText = `position:absolute;left:${-pad(size)}px;top:${-pad(size)}px;width:${wide}px;height:${wide}px;pointer-events:none`;
  return one;
}
function paint({size, of, tones, spin}, sheets) {
  const px = Math.round((size + 2 * pad(size)) * scale), chip = gl && !gl.isContextLost() || wake();
  if (chip) {
    const [a, b, c] = [of.lean / 360 * TAU, -of.nod / 360 * TAU, of.at + spin];
    const [ca, sa, cb, sb, cc, sc] = [a, b, c].flatMap(v => [Math.cos(v), Math.sin(v)]);
    if (box.width < px) box.width = box.height = px;
    gl.viewport(0, 0, px, px);
    gl.uniform4f(at.V, px, of.n, Math.min(1, Math.max(0, (size - 18) / 90)), size * scale / 2);
    // from the screen to the ground: the lean, the nod and the turn undone
    gl.uniformMatrix3fv(at.M, false, [ca * cc - sa * sb * sc, -sa * cb, -ca * sc - sa * sb * cc, sa * cc + ca * sb * sc, ca * cb, -sa * sc + ca * sb * cc, cb * sc, -sb, cb * cc]);
    gl.uniform3fv(at.C, tones.flat());
    gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); gl.drawArrays(gl.TRIANGLES, 0, 3);
  }
  for (const one of sheets) {
    const x = one.getContext("2d");
    x.clearRect(0, 0, px, px);
    if (chip) x.drawImage(box, 0, box.height - px, px, px, 0, 0, px, px);
    else plain(x, px / 2, size * scale / 2, tones);
  }
}
// Without a graphics chip: a plain lit disc in the project's colour.
function plain(x, c, R, tones) {
  const light = x.createRadialGradient(c - R * .4, c - R * .4, 0, c, c, R * 1.1);
  for (const [stop, tone] of [[0, 2], [.55, 1], [1, 5]]) light.addColorStop(stop, `oklab(${tones[tone].join(" ")})`);
  x.fillStyle = light; x.beginPath(); x.arc(c, c, R, 0, TAU); x.fill();
}

// Every place on the page (#main) that has no picture yet gets one, the one it had before the page was drawn anew where there is one.
// A hidden window paints nothing: view.js asks again once it shows.
export function planets(page) {
  if (document.hidden) return;
  const now = Math.min(3, Math.max(1, window.devicePixelRatio || 1));
  if (now !== scale || gl?.isContextLost()) worlds.clear();  // another screen, or the chip has forgotten all it painted
  scale = now;
  for (const place of page.querySelectorAll?.(".orb:empty") ?? []) {
    const id = place.dataset.orb, [project, name, size, works] = JSON.parse(id), of = KIND.get(kind(name));
    const world = worlds.get(id) ?? {works, size, of, tones: colours(hue(project), of.dh), spin: 0, sheets: []};
    let picture = world.sheets.find(one => !one.isConnected);
    if (!picture && page.inert) continue;  // a covered page, as a hidden window: side.js has it drawn again once it is seen
    if (!picture) { world.sheets.push(picture = sheet(world)); paint(world, [picture]); }
    worlds.set(id, world);
    place.append(picture);
  }
  for (const [id, world] of worlds) {  // one whose work has ended is forgotten: at its next work it starts from rest
    if (world.works && !(world.sheets = world.sheets.filter(one => one.isConnected)).length) worlds.delete(id);
  }
  if (!clock) turn();
}
// The ones at work that he can see, each a little further on from where it was; no clock runs while none works, in a hidden window, under the chat (side.js), with
// motion off or without a graphics chip, whose plain disc shows no turn.
function turn(before = performance.now()) {
  const now = performance.now(), busy = [...worlds.values()].filter(world => world.works && world.sheets.some(one => !one.closest("[inert]")));
  clock = 0;
  if (!gl || !busy.length || document.hidden || still()) return;
  for (const world of now > before ? busy : []) {
    world.spin += Math.min(now - before, 1000) / 1000 / world.of.turn * TAU;
    paint(world, world.sheets);
  }
  const pace = Math.max(6, ...busy.map(({size, of}) => Math.min(30, size * scale / 2 * TAU / of.turn / .55)));
  clock = setTimeout(turn, 1000 / pace, now);
}
function still() {  // asked only once a planet turns: Node, where the tests load this page's modules, has no matchMedia
  if (!quiet) (quiet = matchMedia("(prefers-reduced-motion: reduce)")).addEventListener("change", () => { if (!clock) turn(); });
  return quiet.matches;
}
