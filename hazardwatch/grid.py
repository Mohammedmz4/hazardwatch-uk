"""Approximate inverse British National Grid and OSGB36 to WGS84.
Ordnance Survey, A guide to coordinate systems in Great Britain, appendices.
Only for rounded, metre-scale analytical data. Never use for navigation.
"""
import numpy as np


def convert(east, north):
    e, n = np.asarray(east, float), np.asarray(north, float)
    a, b, k = 6377563.396, 6356256.909, .9996012717
    ecc = 1 - (b/a)**2
    r = (a-b)/(a+b)
    origin = np.deg2rad(49)
    phi = origin + (n+100000)/(a*k)
    sin, cos, tan = np.sin, np.cos, np.tan
    for _ in range(5):
        d, s = phi-origin, phi+origin
        arc = b*k*((1+r+1.25*(r**2+r**3))*d
                   - (3*r+3*r**2+21*r**3/8)*sin(d)*cos(s)
                   + 15/8*(r**2+r**3)*sin(2*d)*cos(2*s)
                   - 35/24*r**3*sin(3*d)*cos(3*s))
        phi += (n+100000-arc)/(a*k)
    v = a*k/np.sqrt(1-ecc*sin(phi)**2)
    rho = v*(1-ecc)/(1-ecc*sin(phi)**2)
    h, t, u = v/rho-1, tan(phi), (e-400000)/v
    lat = phi-t*v/rho*(u**2/2-(5+3*t**2+h-9*t**2*h)*u**4/24
                       +(61+90*t**2+45*t**4)*u**6/720)
    lon = np.deg2rad(-2)+(u-(v/rho+2*t**2)*u**3/6
                          +(5+28*t**2+24*t**4)*u**5/120)/cos(phi)
    radius = a/np.sqrt(1-ecc*sin(lat)**2)
    x, y, z = radius*cos(lat)*cos(lon), radius*cos(lat)*sin(lon), radius*(1-ecc)*sin(lat)
    rx, ry, rz = np.deg2rad(np.array([.1502,.2470,.8421])/3600)
    scale = 1-20.4894e-6
    X = 446.448+scale*x-rz*y+ry*z
    Y = -125.157+rz*x+scale*y-rx*z
    Z = 542.060-ry*x+rx*y+scale*z
    w = 1-(6356752.314245/6378137)**2
    for _ in range(5):
        lat = np.arctan2(Z+w*6378137*sin(lat)/np.sqrt(1-w*sin(lat)**2), np.hypot(X,Y))
    return np.rad2deg(lat), np.rad2deg(np.arctan2(Y,X))
