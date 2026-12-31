# PURPOSE: CELL ZETA — Geodesic & Perspective Physics Calculator Engine.
"""CELL ZETA — Geodesic & Perspective Physics Calculator Engine.

Pure standard-library mathematics, no network:

  sphere       great-circle distance and bearings (haversine on a mean-radius sphere)
  wgs84        geodesic distance and bearings on the WGS84 ellipsoid (Vincenty inverse)
  perspective  apparent angular size and the projection of a physical size onto a
               sensor with a given horizontal field of view

Every result echoes its inputs and names the method used, so a number is always
traceable to a formula.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Tuple

WGS84_A = 6378137.0
WGS84_F = 1.0 / 298.257223563
WGS84_B = WGS84_A * (1.0 - WGS84_F)
MEAN_EARTH_RADIUS = 6371008.8


class GeodesicError(Exception):
    """Raised for invalid coordinates or parameters."""


def _validate_lat_lon(lat: float, lon: float) -> Tuple[float, float]:
    lat = float(lat)
    lon = float(lon)
    if not (-90.0 <= lat <= 90.0):
        raise GeodesicError("latitude out of range [-90, 90]: {}".format(lat))
    if not (-180.0 <= lon <= 180.0):
        raise GeodesicError("longitude out of range [-180, 180]: {}".format(lon))
    return lat, lon


def _normalise_bearing(deg: float) -> float:
    return (deg + 360.0) % 360.0


def haversine(
    lat1: float, lon1: float, lat2: float, lon2: float,
    radius: float = MEAN_EARTH_RADIUS,
) -> Dict[str, Any]:
    """Great-circle distance and initial bearing on a sphere of `radius` metres."""
    lat1, lon1 = _validate_lat_lon(lat1, lon1)
    lat2, lon2 = _validate_lat_lon(lat2, lon2)
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    h = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlmb / 2.0) ** 2
    h = min(1.0, max(0.0, h))
    central_angle = 2.0 * math.asin(math.sqrt(h))
    distance = radius * central_angle
    y = math.sin(dlmb) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlmb)
    bearing = _normalise_bearing(math.degrees(math.atan2(y, x)))
    return {
        "method": "haversine (sphere)",
        "radius_m": radius,
        "distance_m": round(distance, 3),
        "distance_km": round(distance / 1000.0, 6),
        "central_angle_deg": round(math.degrees(central_angle), 9),
        "initial_bearing_deg": round(bearing, 6),
    }


def vincenty_inverse(
    lat1: float, lon1: float, lat2: float, lon2: float,
    max_iterations: int = 200, tolerance: float = 1e-12,
) -> Dict[str, Any]:
    """Geodesic distance and both bearings on the WGS84 ellipsoid (Vincenty inverse)."""
    lat1, lon1 = _validate_lat_lon(lat1, lon1)
    lat2, lon2 = _validate_lat_lon(lat2, lon2)
    if abs(lat1 - lat2) < 1e-15 and abs(lon1 - lon2) < 1e-15:
        return {
            "method": "vincenty inverse (WGS84)",
            "distance_m": 0.0,
            "distance_km": 0.0,
            "initial_bearing_deg": 0.0,
            "final_bearing_deg": 0.0,
            "iterations": 0,
            "converged": True,
        }

    a, b, f = WGS84_A, WGS84_B, WGS84_F
    L = math.radians(lon2 - lon1)
    U1 = math.atan((1.0 - f) * math.tan(math.radians(lat1)))
    U2 = math.atan((1.0 - f) * math.tan(math.radians(lat2)))
    sinU1, cosU1 = math.sin(U1), math.cos(U1)
    sinU2, cosU2 = math.sin(U2), math.cos(U2)

    lam = L
    iterations = 0
    converged = False
    sin_sigma = cos_sigma = sigma = 0.0
    cos2_alpha = 0.0
    cos_2sm = 1.0

    while iterations < max_iterations:
        iterations += 1
        sin_lam, cos_lam = math.sin(lam), math.cos(lam)
        sin_sigma = math.sqrt(
            (cosU2 * sin_lam) ** 2 + (cosU1 * sinU2 - sinU1 * cosU2 * cos_lam) ** 2
        )
        if sin_sigma == 0.0:
            return {
                "method": "vincenty inverse (WGS84)",
                "distance_m": 0.0,
                "distance_km": 0.0,
                "initial_bearing_deg": 0.0,
                "final_bearing_deg": 0.0,
                "iterations": iterations,
                "converged": True,
            }
        cos_sigma = sinU1 * sinU2 + cosU1 * cosU2 * cos_lam
        sigma = math.atan2(sin_sigma, cos_sigma)
        sin_alpha = cosU1 * cosU2 * sin_lam / sin_sigma
        cos2_alpha = 1.0 - sin_alpha ** 2
        cos_2sm = cos_sigma - 2.0 * sinU1 * sinU2 / cos2_alpha if cos2_alpha != 0.0 else 0.0
        C = f / 16.0 * cos2_alpha * (4.0 + f * (4.0 - 3.0 * cos2_alpha))
        lam_prev = lam
        lam = L + (1.0 - C) * f * sin_alpha * (
            sigma + C * sin_sigma * (cos_2sm + C * cos_sigma * (-1.0 + 2.0 * cos_2sm ** 2))
        )
        if abs(lam - lam_prev) < tolerance:
            converged = True
            break

    if not converged:
        fallback = haversine(lat1, lon1, lat2, lon2)
        return {
            "method": "vincenty inverse (WGS84) did not converge; fell back to haversine",
            "converged": False,
            "iterations": iterations,
            "distance_m": fallback["distance_m"],
            "distance_km": fallback["distance_km"],
            "initial_bearing_deg": fallback["initial_bearing_deg"],
            "final_bearing_deg": None,
            "note": "antipodal or near-antipodal pair; Vincenty inverse is known to fail there",
        }

    u_sq = cos2_alpha * (a * a - b * b) / (b * b)
    A = 1.0 + u_sq / 16384.0 * (4096.0 + u_sq * (-768.0 + u_sq * (320.0 - 175.0 * u_sq)))
    B = u_sq / 1024.0 * (256.0 + u_sq * (-128.0 + u_sq * (74.0 - 47.0 * u_sq)))
    delta_sigma = B * sin_sigma * (
        cos_2sm + B / 4.0 * (
            cos_sigma * (-1.0 + 2.0 * cos_2sm ** 2)
            - B / 6.0 * cos_2sm * (-3.0 + 4.0 * sin_sigma ** 2) * (-3.0 + 4.0 * cos_2sm ** 2)
        )
    )
    distance = b * A * (sigma - delta_sigma)

    alpha1 = math.degrees(math.atan2(
        cosU2 * math.sin(lam),
        cosU1 * sinU2 - sinU1 * cosU2 * math.cos(lam),
    ))
    alpha2 = math.degrees(math.atan2(
        cosU1 * math.sin(lam),
        -sinU1 * cosU2 + cosU1 * sinU2 * math.cos(lam),
    ))

    return {
        "method": "vincenty inverse (WGS84)",
        "distance_m": round(distance, 3),
        "distance_km": round(distance / 1000.0, 6),
        "initial_bearing_deg": round(_normalise_bearing(alpha1), 6),
        "final_bearing_deg": round(_normalise_bearing(alpha2), 6),
        "iterations": iterations,
        "converged": True,
    }


def apparent_angular_size(size_m: float, distance_m: float) -> Dict[str, Any]:
    """Angular diameter of an object of `size_m` seen from `distance_m`."""
    size_m = float(size_m)
    distance_m = float(distance_m)
    if size_m <= 0:
        raise GeodesicError("size_m must be > 0")
    if distance_m <= 0:
        raise GeodesicError("distance_m must be > 0")
    theta = 2.0 * math.atan(size_m / (2.0 * distance_m))
    return {
        "method": "angular diameter: 2 * atan(size / (2 * distance))",
        "angular_size_deg": round(math.degrees(theta), 9),
        "angular_size_rad": round(theta, 12),
        "angular_size_arcmin": round(math.degrees(theta) * 60.0, 6),
    }


def project_pixels(
    size_m: float, distance_m: float,
    image_width_px: int = 1920, horizontal_fov_deg: float = 60.0,
) -> Dict[str, Any]:
    """Size in pixels of an object projected through a pinhole camera."""
    angular = apparent_angular_size(size_m, distance_m)
    image_width_px = int(image_width_px)
    horizontal_fov_deg = float(horizontal_fov_deg)
    if image_width_px <= 0:
        raise GeodesicError("image_width_px must be > 0")
    if not (0.0 < horizontal_fov_deg < 180.0):
        raise GeodesicError("horizontal_fov_deg must be in (0, 180)")
    focal_px = (image_width_px / 2.0) / math.tan(math.radians(horizontal_fov_deg) / 2.0)
    # projected extent = focal_px * tan(angular radius) * 2
    radius_px = focal_px * math.tan(math.radians(angular["angular_size_deg"]) / 2.0)
    return {
        "method": "pinhole projection: focal_px = (width/2)/tan(fov/2)",
        "focal_length_px": round(focal_px, 4),
        "object_width_px": round(radius_px * 2.0, 4),
        "fraction_of_frame": round((radius_px * 2.0) / image_width_px, 6),
        "angular_size_deg": angular["angular_size_deg"],
        "image_width_px": image_width_px,
        "horizontal_fov_deg": horizontal_fov_deg,
    }


def geodesic_calculator(mode: str = "wgs84", **kwargs: Any) -> Dict[str, Any]:
    """Dispatch for the CELL ZETA tool.

    mode="wgs84"        lat1,lon1,lat2,lon2
    mode="sphere"       lat1,lon1,lat2,lon2[,radius_m]
    mode="perspective"  size_m,distance_m[,image_width_px,horizontal_fov_deg]
    mode="compare"      lat1,lon1,lat2,lon2  (both models side by side)
    """
    mode = (mode or "wgs84").strip().lower()
    if mode == "sphere":
        return haversine(
            kwargs["lat1"], kwargs["lon1"], kwargs["lat2"], kwargs["lon2"],
            float(kwargs.get("radius_m", MEAN_EARTH_RADIUS)),
        )
    if mode == "wgs84":
        return vincenty_inverse(
            kwargs["lat1"], kwargs["lon1"], kwargs["lat2"], kwargs["lon2"]
        )
    if mode == "compare":
        sphere = haversine(kwargs["lat1"], kwargs["lon1"], kwargs["lat2"], kwargs["lon2"])
        ellipsoid = vincenty_inverse(kwargs["lat1"], kwargs["lon1"], kwargs["lat2"], kwargs["lon2"])
        return {
            "method": "haversine vs vincenty (same endpoints)",
            "sphere": sphere,
            "wgs84": ellipsoid,
            "difference_m": round(abs(ellipsoid["distance_m"] - sphere["distance_m"]), 3),
        }
    if mode == "perspective":
        angular = apparent_angular_size(kwargs["size_m"], kwargs["distance_m"])
        projection = project_pixels(
            kwargs["size_m"], kwargs["distance_m"],
            kwargs.get("image_width_px", 1920),
            kwargs.get("horizontal_fov_deg", 60.0),
        )
        return {
            "method": "perspective: angular diameter + pinhole projection",
            "apparent": angular,
            "projection": projection,
        }
    raise GeodesicError(
        "unknown mode '{}': use wgs84, sphere, compare or perspective".format(mode)
    )
