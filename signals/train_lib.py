import numpy as np
from scipy import ndimage as ndi
def grp(n):
    if n=='dist': return 'geo'
    if n in ('sim25','geod','geod_ratio','sim_seedring'): return 'aef'
    if n[0]=='e' and n[1:].isdigit(): return 'aefraw'
    if n.startswith('d1') or n.startswith('d2') or n.startswith('chg'): return 'aefchg'
    if n.startswith(('ndvi','br_','ndbi','ls_')): return 'ls'
    return 'osm'
CFG={'distance only':['geo'],'+embedding similarity':['geo','aef'],'+raw embedding':['geo','aef','aefraw'],
 '+embedding change 2017-25':['geo','aef','aefraw','aefchg'],'+Landsat construction':['geo','aef','aefraw','ls'],
 'all satellite':['geo','aef','aefraw','aefchg','ls'],'all satellite + OSM blocks':['geo','aef','aefraw','aefchg','ls','osm'],
 'construction only (dist+LS+chg)':['geo','aefchg','ls'],'distance + OSM blocks':['geo','osm']}
def mask_from(p,W,r,c,thr):
    p=ndi.gaussian_filter(p.reshape(W,W),1.0); m=p>thr
    lab,n=ndi.label(m,structure=np.ones((3,3)))
    if n==0: return np.zeros((W,W),bool)
    l=lab[r,c]
    if l==0:
        d,(ir,ic)=ndi.distance_transform_edt(lab==0,return_indices=True)
        if d[r,c]>3: return np.zeros((W,W),bool)
        l=lab[ir[r,c],ic[r,c]]
    return ndi.binary_fill_holes(lab==l)
iou=lambda a,b: (a&b).sum()/max((a|b).sum(),1)
