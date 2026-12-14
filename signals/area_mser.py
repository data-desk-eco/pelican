import numpy as np, pandas as pd, sys, pickle, warnings
from scipy import ndimage as ndi
exec(open('area_quiet.py').read().split("for st,et in")[0])
q=np.maximum(ndi.median_filter(sea,3)/0.15, ndi.median_filter(ev,3)/0.6); q[~land]=9      # 1.0 = the loose rule above
levels=np.round(np.arange(0.5,1.81,0.05),2); labs=[]
for lv in levels:
    m=ndi.binary_opening(q<lv,iterations=2); m=ndi.binary_fill_holes(ndi.binary_closing(m,iterations=1)); lab,n=ndi.label(m)
    sz=np.r_[0,ndi.sum(m,lab,range(1,n+1))]; lab[sz[lab]<100]=0; labs.append((lab,sz))
# oracle over levels, and fixed levels
rows=[]
for r in refs.itertuples():
    best=[]
    for lab,sz in labs:
        ids=np.unique(lab[r.mask]); best.append(max([iou(lab==i,r.mask) for i in ids[ids>0]],default=0))
    rows.append([r.name[:28],round(r.mask.sum()/100,1)]+[round(b,2) for b in best])
R=pd.DataFrame(rows,columns=['name','ha']+[str(l) for l in levels])
print('oracle level per site',R.iloc[:,2:].max(1).mean().round(3))
# maximally stable regions: follow each region up the levels and keep it where its area grows least
K=len(levels); chosen=[]   # (level index, label)
def parent(k,i):  # region at level k+1 containing region i of level k
    lab,_=labs[k]; nl,_=labs[k+1]; v=nl[lab==i]; v=v[v>0]; return np.bincount(v).argmax() if len(v) else 0
stab={}; par={}
for k in range(K-3):
    lab,sz=labs[k]
    for i in range(1,len(sz)):
        if sz[i]<100: continue
        a=i;kk=k
        for s in range(3):
            a=parent(kk,a); kk+=1
            if a==0: break
            if s==0: par[(k,i)]=(k+1,a)
        if a==0: continue
        stab[(k,i)]=(labs[kk][1][a]-sz[i])/sz[i]     # relative growth over three levels
# a region is kept if it is a local minimum of growth along its chain and grows by under 25%
CAP=float(sys.argv[2]) if len(sys.argv)>2 else 1e9
out=np.zeros((H,W),int); n=0; taken=np.zeros((H,W),bool)
for (k,i),g in sorted(stab.items(),key=lambda x:x[1]):
    if g>0.25: break
    if labs[k][1][i]>CAP*100: continue
    m=labs[k][0]==i
    if (taken&m).sum()>0.2*m.sum(): continue
    n+=1; out[m&~taken]=n; taken|=m
print('stable regions',n); S=score(out,'stable'); pickle.dump(dict(out=out,q=q,R=S),open(f'{D}/stable.pkl','wb'))
