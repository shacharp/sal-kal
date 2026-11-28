"""Local shopping polygon, coordinates in GeoJSON order [longitude, latitude]."""
import math

MAX_VERTICES = 100


def active(prefs):
    return prefs.get('polygon') if prefs.get('area') == 'polygon' else None


def _cross(a, b, c):
    return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])


def _on(a, b, p):
    return abs(_cross(a,b,p)) <= 1e-12 and all(min(a[i],b[i])-1e-10 <= p[i] <= max(a[i],b[i])+1e-10 for i in (0,1))


def _intersects(a,b,c,d):
    x,y,z,w = _cross(a,b,c),_cross(a,b,d),_cross(c,d,a),_cross(c,d,b)
    return (x*y < 0 and z*w < 0) or any((_on(a,b,c),_on(a,b,d),_on(c,d,a),_on(c,d,b)))


def clean(value):
    if value is None:
        return None
    if not isinstance(value,list) or not 3 <= len(value) <= MAX_VERTICES:
        raise ValueError('polygon needs 3–100 vertices')
    pts=[]
    for v in value:
        if not isinstance(v,list) or len(v)!=2 or any(type(x) not in (int,float) or not math.isfinite(x) for x in v):
            raise ValueError('invalid vertex')
        lon,lat=v
        if not (34 <= lon <= 36 and 29 <= lat <= 34):
            raise ValueError('vertex outside supported region')
        pts.append([round(lon,7),round(lat,7)])
    if len(set(map(tuple,pts))) != len(pts):
        raise ValueError('duplicate vertex')
    n=len(pts)
    for i in range(n):
        prev,cur,nxt = pts[i-1],pts[i],pts[(i+1)%n]
        if abs(_cross(prev,cur,nxt)) <= 1e-12 and (_on(prev,cur,nxt) or _on(cur,nxt,prev)):
            raise ValueError("overlapping adjacent edges")
        for j in range(i+1,n):
            if j==i+1 or (i==0 and j==n-1):
                continue
            if _intersects(pts[i],pts[(i+1)%n],pts[j],pts[(j+1)%n]):
                raise ValueError('polygon edges intersect')
    a=pts[0]
    if abs(sum(_cross(a,pts[i],pts[i+1]) for i in range(1,n-1))) < 1e-10:
        raise ValueError('polygon area too small')
    return pts


def contains(poly, lat, lon):
    if not poly or lat is None or lon is None:
        return False
    p=(lon,lat); inside=False
    for a,b in zip(poly,poly[1:]+poly[:1]):
        if _on(a,b,p):
            return True
        if (a[1]>lat)!=(b[1]>lat) and lon < (b[0]-a[0])*(lat-a[1])/(b[1]-a[1])+a[0]:
            inside=not inside
    return inside


def includes(poly, ll, exact=True):
    """Unknown or town-only coordinates cannot establish membership."""
    return bool(exact and ll and contains(poly,*ll[:2]))
