import numpy as np, pandas as pd, json, sys, pickle, duckdb, warnings
from scipy import ndimage as ndi
from skimage.segmentation import watershed
from pyproj import Transformer
from shapely import wkt as swkt
from shapely.ops import transform as stransform
from rasterio.features import rasterize
from rasterio.transform import from_origin
warnings.filterwarnings('ignore')
D=f'area/{sys.argv[1]}'; pl=json.load(open(f'{D}/plan.json')); H,W=pl['WY'],pl['WX']; L=pickle.load(open(f'{D}/layers.pkl','rb'))
tr=from_origin(pl['x0'],pl['ytop'],10,10); t=Transformer.from_crs(4326,pl['crs'],always_xy=True); ti=Transformer.from_crs(pl['crs'],4326,always_xy=True)
lo0,la0=ti.transform(pl['x0'],pl['ytop']-H*10); lo1,la1=ti.transform(pl['x0']+W*10,pl['ytop'])
c=duckdb.connect(); c.sql("load spatial")
refs=c.sql(f"select id,kind,coalesce(name,kind) name,hectares,st_astext(geometry) wkt from 'data-desk_sites_data.parquet' where geometry is not null and method<>'model' and lat between {la0} and {la1} and lon between {lo0} and {lo1} order by hectares desc").df()
refs['mask']=[rasterize([stransform(lambda x,y,z=None:t.transform(x,y),swkt.loads(w))],out_shape=(H,W),transform=tr).astype(bool) for w in refs.wkt]
iou=lambda a,b:(a&b).sum()/max((a|b).sum(),1)
def score(lab,nm):
    rows=[]
    for r in refs.itertuples():
        ids,cnt=np.unique(lab[r.mask],return_counts=True); best=0;ba=0
        for i in ids[ids>0]:
            m=lab==i; v=iou(m,r.mask)
            if v>best: best=v; ba=m.sum()/100
        rows.append((r.name[:30],round(r.mask.sum()/100,1),round(best,2),round(ba,1)))
    R=pd.DataFrame(rows,columns=['name','ref_ha',nm,nm+'_ha']); print(R.to_string()); print(nm,'mean IoU',R[nm].mean().round(3),'segments',lab.max()); return R
sea=np.nan_to_num(L['season'],nan=1); ev=np.nan_to_num(L['events'],nan=9); land=~L['water']
for st,et in ((0.12,0.5),(0.15,0.6),(0.10,0.4)):
    quiet=land&(ndi.median_filter(sea,3)<st)&(ndi.median_filter(ev,3)<et)
    q=ndi.binary_opening(quiet,iterations=2); q=ndi.binary_fill_holes(ndi.binary_closing(q,iterations=1))
    lab,n=ndi.label(q); sz=ndi.sum(q,lab,range(1,n+1)); lab[np.isin(lab,np.where(sz<100)[0]+1)]=0
    lab,_=ndi.label(lab>0); print('\nseason<',st,'events<',et,'quiet share of land',round(quiet.sum()/land.sum(),2)); R=score(lab,'quiet')
