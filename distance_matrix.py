import math
import numpy as np

def haversine_km(a, b):
    R = 6371.0
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = math.sin(dlat/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin(dlon/2)**2
    return 2 * R * math.asin(math.sqrt(h))

def build_time_matrix(points, avg_speed_kmph=25):
    n = len(points)
    m = np.zeros((n, n), dtype=int)
    for i in range(n):
        for j in range(n):
            if i == j:
                m[i, j] = 0
            else:
                km = haversine_km(points[i], points[j])
                hours = km / avg_speed_kmph
                m[i, j] = int(hours * 3600)
    return m
