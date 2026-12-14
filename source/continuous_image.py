"""Single serpentine path confined to disjoint horizontal bands."""
import math
import cv2
import numpy as np

def continuous_image(gray, x, y, width, height, spacing, mode):
    if not all(math.isfinite(v) for v in (x,y,width,height,spacing)) or min(width,height)<=0:
        return []
    pitch=max(0.7,min(12.,float(spacing)))
    rows=max(1,min(600,int(height/pitch)))
    pitch=height/rows
    count=max(16,min(5000,int(width/.12)+1))
    # Bound memory and G-code size even for unusually large images.
    count=min(count,max(16,240000//rows))
    tones=1-cv2.resize(gray,(count,rows),interpolation=cv2.INTER_AREA).astype(float)/255
    path=[]
    for row in range(rows):
        order=range(count) if row%2==0 else range(count-1,-1,-1)
        for col in order:
            u=col/(count-1)
            darkness=tones[row,col]**1.3
            phase=2*math.pi*(u*width/max(.8,pitch*.8))
            wave=math.sin(phase)
            if mode=='continuous_ribbon':
                wave=2/math.pi*math.asin(wave)
            # A clear gap remains between bands; fade at edges for clean turns.
            fade=min(1.,u*20,(1-u)*20)
            offset=.32*pitch*darkness*wave*fade
            path.append([round(x+u*width,3),round(y+(row+.5)*pitch+offset,3)])
    return [path]
