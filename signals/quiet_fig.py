import numpy as np, pickle, sys, requests, io, warnings
from PIL import Image
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
warnings.filterwarnings('ignore')
names=sys.argv[1:]; fig,ax=plt.subplots(len(names),3,figsize=(30,6.2*len(names)),squeeze=False)
for i,nm in enumerate(names):
    Q=pickle.load(open(f'area/{nm}/quiet.pkl','rb')); pl=Q['pl']; H,W=pl['WY'],pl['WX']; e=pl['crs'].split(':')[1]; ext=(0,W,H,0)
    im=Image.open(io.BytesIO(requests.get('https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/export',params=dict(bbox=f"{pl['x0']},{pl['ytop']-H*10},{pl['x0']+W*10},{pl['ytop']}",bboxSR=e,imageSR=e,size=f'{W},{H}',format='jpg',f='image'),timeout=90).content))
    def refline(a,lw=1.4):
        for m in Q['refs']['mask']: a.contour(m.astype(float),levels=[0.5],colors='white',linewidths=lw)
    ax[i,0].imshow(im,extent=ext); refline(ax[i,0])
    ax[i,1].imshow(np.ma.masked_where(~Q['land'],Q['q']),extent=ext,cmap='viridis_r',vmin=0.4,vmax=2.5); refline(ax[i,1],1.0)
    out=Q['out']; rng=np.random.default_rng(5); lut=np.r_[[[0,0,0]],rng.random((out.max(),3))*0.75+0.25]
    ax[i,2].imshow(im,extent=ext); ax[i,2].imshow(np.dstack([lut[out],(out>0)*0.6]),extent=ext); refline(ax[i,2])
    if len(Q['src']): ax[i,2].scatter(Q['src'].c,Q['src'].r,s=9,c='yellow',edgecolors='black',linewidths=0.4)
    R,G=Q['R'],Q['G']; ax[i,0].set_ylabel(nm,fontsize=15)
    ax[i,0].set_title(f"Esri imagery, {len(R)} archive outlines",fontsize=13); ax[i,1].set_title(f"Quietness from {Q['ndates']} clear Sentinel-2 dates (yellow = quiet)",fontsize=13)
    g=f"; same-site flare pairs joined {G['same_joined']:.0%}, different-site pairs split {G['diff_split']:.0%}" if G.get('same_joined') is not None and G.get('diff_split') is not None else ''
    ax[i,2].set_title(f"{out.max()} stable regions; mean IoU {R.iou.mean():.2f}{g}",fontsize=13)
    for a in ax[i]: a.set_xticks([]); a.set_yticks([])
plt.tight_layout(); plt.savefig('area/quiet_sites.jpg',dpi=62); print('ok')
