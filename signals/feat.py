import numpy as np, pandas as pd, json, os
from pyproj import Transformer
from shapely import wkt as swkt
from shapely.ops import transform as stransform
from shapely.geometry import LineString
from rasterio.features import rasterize
from rasterio.transform import from_origin
from scipy import ndimage as ndi
from skimage.graph import MCP_Geometric
AY=[2017,2021,2025]
PUBLIC={'motorway','trunk','primary','secondary','tertiary','unclassified','residential','living_street','motorway_link','trunk_link','primary_link','secondary_link','tertiary_link'}
def deq(a):
    v=a.astype(np.float32)/127.5; return v*np.abs(v)
def unit(e): return e/(np.linalg.norm(e,axis=0,keepdims=True)+1e-9)
def geom(pl):
    W=pl['W']; x0=pl['tw']+pl['c0']*10; ytop=pl['ts']+(pl['r0']+W)*10
    return W,from_origin(x0,ytop,10,10),Transformer.from_crs(4326,pl['crs'],always_xy=True)
def rc(pl,lat,lon):
    W,tr,t=geom(pl); x,y=t.transform(lon,lat); c,r=~tr*(x,y); return int(r),int(c)
class Site:
    def __init__(s,pl,row):
        s.pl=pl; s.key=pl['key']; W,tr,t=geom(pl); s.W=W; s.tr=tr; s.t=t
        s.E={y:deq(np.load(f'aef/{s.key}_{y}.npy')) for y in AY if os.path.exists(f'aef/{s.key}_{y}.npy')}
        s.valid=np.abs(s.E[2025]).sum(0)>0
        g=stransform(lambda x,y,z=None:t.transform(x,y),swkt.loads(row.wkt)); s.poly=g
        s.ref=rasterize([g],out_shape=(W,W),transform=tr).astype(bool)
        s.ref_frac=s.ref.sum()*100/max(g.area,1)
        s.ls=None
        if os.path.exists(f'ls/{s.key}.npy'): s._landsat(np.load(f'ls/{s.key}.npy').astype(np.float32))
        s.osm=None
        if os.path.exists(f'osm/{s.key}.json'): s._osm(json.load(open(f'osm/{s.key}.json')))
        s._aef()
    def _aef(s):
        E=s.E; s.d={}
        if 2017 in E and 2021 in E:
            s.d['d1721']=1-(E[2017]*E[2021]).sum(0); s.d['d2125']=1-(E[2021]*E[2025]).sum(0); s.d['d1725']=1-(E[2017]*E[2025]).sum(0)
            s.dv=E[2025]-E[2017]
    def _landsat(s,L):
        T=L.shape[0]; H=L.shape[2]; red,nir,sw=L[:,0],L[:,1],L[:,2]
        ser={'ndvi':(nir-red)/(nir+red+1e-6),'br':(red+nir+sw)/3,'ndbi':(sw-nir)/(sw+nir+1e-6)}
        s.ls={}; s.nyears=int(np.isfinite(red).any(axis=(1,2)).sum())
        for k,a in ser.items():
            a=a.reshape(T,-1); a=a-np.nanmedian(a,axis=1,keepdims=True)
            a=pd.DataFrame(a).interpolate(limit_direction='both').to_numpy(dtype=np.float32)
            a=np.nan_to_num(a); a=ndi.median_filter(a,size=(3,1),mode='nearest')
            cs=np.cumsum(a,0); cs2=np.cumsum(a*a,0); tot=cs[-1]; tot2=cs2[-1]
            best=np.zeros(a.shape[1],np.float32); by=np.zeros(a.shape[1],np.float32); dl=np.zeros(a.shape[1],np.float32)
            for i in range(3,T-3):
                mb=cs[i-1]/i; ma=(tot-cs[i-1])/(T-i)
                vb=cs2[i-1]/i-mb**2; va=(tot2-cs2[i-1])/(T-i)-ma**2
                sc=np.abs(ma-mb)/(np.sqrt(np.clip((vb*i+va*(T-i))/T,0,None))+0.02)
                m=sc>best; best[m]=sc[m]; by[m]=1984+i; dl[m]=(ma-mb)[m]
            up=lambda v: np.repeat(np.repeat(v.reshape(H,H),3,0),3,1)[:s.W,:s.W]
            s.ls[k]=dict(series=a,H=H,mag=up(best),year=up(by),delta=up(dl))
    def _osm(s,j):
        W=s.W; cut=[];fence=[];priv=[];rail=[];gates=0
        for src,sub,cls,pv,w in j:
            g=stransform(lambda x,y,z=None:s.t.transform(x,y),swkt.loads(w))
            if src=='seg' and sub=='road':
                if cls in PUBLIC and not pv: cut.append(g)
                else: priv.append(g)
            elif src=='seg' and sub=='rail': rail.append(g)
            elif src=='water' and g.geom_type in ('LineString','MultiLineString'): cut.append(g)
            elif src=='infra' and sub=='barrier':
                if g.geom_type in ('LineString','MultiLineString','Polygon'): fence.append(g.boundary if g.geom_type=='Polygon' else g)
                elif cls in ('gate','lift_gate','entrance','swing_gate','sliding_gate'): gates+=1
        ras=lambda L: rasterize(L,out_shape=(W,W),transform=s.tr,all_touched=True).astype(bool) if L else np.zeros((W,W),bool)
        s.osm=dict(road=ras(cut),fence=ras(fence)|ras(rail),priv=ras(priv),n=(len(cut),len(fence),len(priv),gates))
    def seed_ok(s,r,c): return 2<=r<s.W-2 and 2<=c<s.W-2
    def features(s,r,c,groups):
        W=s.W; F={}; rr,cc=np.mgrid[0:W,0:W]; dist=np.hypot(rr-r,cc-c)*10
        if 'geo' in groups: F['dist']=dist
        E=s.E[2025]; es=unit(E[:,r-1:r+2,c-1:c+2].reshape(64,-1).mean(1)[:,None,None])
        sim=(E*es).sum(0)
        if 'aef' in groups:
            F['sim25']=sim
            cost=np.clip(1-sim,0,None)+0.02; m=MCP_Geometric(cost); cst,_=m.find_costs([(r,c)]); F['geod']=cst
            F['geod_ratio']=cst/(dist/10+1)
            F['sim_seedring']=ndi.uniform_filter(sim,5)
        if 'aefraw' in groups:
            for i in range(64): F[f'e{i}']=E[i]
        if 'aefchg' in groups and s.d:
            for k,v in s.d.items(): F[k]=v; F[k+'_seed']=np.full((W,W),v[r-1:r+2,c-1:c+2].mean(),np.float32)
            dvs=s.dv[:,r-1:r+2,c-1:c+2].reshape(64,-1).mean(1)[:,None,None]
            F['chgsim']=(s.dv*dvs).sum(0)/(np.linalg.norm(s.dv,axis=0)*np.linalg.norm(dvs)+1e-6)
            F['chgmin']=np.minimum(s.d['d1725'],F['d1725_seed'])
        if 'ls' in groups and s.ls:
            for k,d in s.ls.items():
                H=d['H']; i=min(r//3,H-1)*H+min(c//3,H-1); a=d['series']; sv=a[:,i]
                F[f'{k}_mag']=d['mag']; F[f'{k}_year']=d['year']; F[f'{k}_delta']=d['delta']
                F[f'{k}_dyear']=np.abs(d['year']-d['year'][r,c]); F[f'{k}_magseed']=np.full((W,W),d['mag'][r,c],np.float32)
                F[f'{k}_magmin']=np.minimum(d['mag'],d['mag'][r,c])
                ac=a-a.mean(0); sc=sv-sv.mean(); cor=(ac*sc[:,None]).sum(0)/(np.sqrt((ac**2).sum(0)*(sc**2).sum())+1e-6)
                F[f'{k}_corr']=np.repeat(np.repeat(cor.reshape(H,H),3,0),3,1)[:W,:W]
                F[f'{k}_rmse']=np.repeat(np.repeat(np.sqrt(((a-sv[:,None])**2).mean(0)).reshape(H,H),3,0),3,1)[:W,:W]
            F['ls_nyears']=np.full((W,W),s.nyears,np.float32)
        if 'osm' in groups and s.osm:
            for nm,cut in (('road',s.osm['road']),('all',s.osm['road']|s.osm['fence'])):
                cut=cut.copy(); cut[r,c]=False
                lab,_=ndi.label(~cut); F[f'blk_{nm}']=(lab==lab[r,c])&(lab>0)
                m=MCP_Geometric(np.where(cut,100.0,1.0),fully_connected=False); cst,_=m.find_costs([(r,c)]); F[f'cross_{nm}']=np.floor(cst/100)
            F['blk_area']=np.full((W,W),F['blk_road'].sum()/W/W,np.float32)
            dp=ndi.distance_transform_edt(~s.osm['priv'])*10 if s.osm['priv'].any() else np.full((W,W),9999.)
            F['dpriv']=dp; F['osm_n']=np.full((W,W),sum(s.osm['n'][:2]),np.float32)
        names=list(F); return np.stack([np.asarray(F[k],np.float32).ravel() for k in names],1),names
