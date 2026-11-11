"""Existing bus lanes on the study corridor, from LTA's Lane Marking dataset on data.gov.sg.

OpenStreetMap carries no bus-lane tags on Bendemeer Road, but LTA's lane-marking layer shows yellow bus-lane
lines along its southbound kerb. This script downloads the island-wide layer (about 290 MB, cached under
build/cache and never committed), keeps the bus-related markings inside the study bounding box and commits that
subset to data/lta/.

    python -m sgbp.lane_markings          # needs network access once

Contains information from LTA Lane Marking (GEOJSON), made available under the terms of the Singapore Open Data
Licence version 1.0 (https://data.gov.sg/open-data-licence); accessed date in data/lta/manifest.json.
"""
import datetime as dt
import hashlib
import json
import urllib.request

from .paths import BUILD, CONFIG, DATA, load_json, write_json

DATASET = "d_fa71cc0c433275f4d2b0133358cc4fbf"
# Marking codes that describe bus lanes, bus zones and bus give-way (TYP_CD in the layer).
BUS_CODES = {"L", "A1", "A3", "A6", "A7", "Q", "Q1", "Q2", "S", "Y", "D1"}
LTA = DATA / "lta"


def _json(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "sg-bus-priority-sumo"}),
                                timeout=120) as r:
        return json.loads(r.read())


def in_bbox(coords, bbox):
    s, w, n, e = bbox
    return any(s <= lat <= n and w <= lon <= e for lon, lat in coords)


def flat_coords(geom):
    if geom["type"] == "LineString":
        return geom["coordinates"]
    if geom["type"] == "MultiLineString":
        return [p for line in geom["coordinates"] for p in line]
    if geom["type"] == "Polygon":
        return [p for ring in geom["coordinates"] for p in ring]
    if geom["type"] == "MultiPolygon":
        return [p for poly in geom["coordinates"] for ring in poly for p in ring]
    return [geom["coordinates"]]


def subset(features, bbox, codes=BUS_CODES):
    keep = []
    for f in features:
        if f["properties"].get("TYP_CD") in codes and in_bbox(flat_coords(f["geometry"]), bbox):
            p = f["properties"]
            keep.append({"type": "Feature", "geometry": f["geometry"],
                         "properties": {"TYP_CD": p["TYP_CD"], "TYP_NAM": p["TYP_NAM"],
                                        "UNIQUE_ID": p.get("UNIQUE_ID"), "FMEL_UPD_D": p.get("FMEL_UPD_D")}})
    keep.sort(key=lambda f: (f["properties"]["TYP_CD"], f["properties"]["UNIQUE_ID"] or 0))
    return keep


def main():
    meta = _json(f"https://api-production.data.gov.sg/v2/public/api/datasets/{DATASET}/metadata")["data"]
    cache = BUILD / "cache" / f"{DATASET}.geojson"
    if not cache.exists():
        url = _json(f"https://api-open.data.gov.sg/v1/public/api/datasets/{DATASET}/poll-download")["data"]["url"]
        cache.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url, timeout=600) as r:
            cache.write_bytes(r.read())
    raw = cache.read_bytes()
    feats = json.loads(raw)["features"]
    bbox = load_json(CONFIG / "study_area.json")["bbox_swne"]
    keep = subset(feats, bbox)
    LTA.mkdir(parents=True, exist_ok=True)
    with open(LTA / "bus_lane_markings.geojson", "w", encoding="utf-8", newline="\n") as f:
        json.dump({"type": "FeatureCollection", "features": keep}, f, separators=(",", ":"))
    write_json(LTA / "manifest.json", {
        "dataset": "LTA Lane Marking (GEOJSON)",
        "dataset_id": DATASET,
        "url": f"https://data.gov.sg/datasets/{DATASET}/view",
        "publisher": meta.get("managedBy"),
        "last_updated_at": meta.get("lastUpdatedAt"),
        "coverage_start": meta.get("coverageStart"),
        "accessed_utc": dt.datetime.fromtimestamp(cache.stat().st_mtime, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "licence": "Singapore Open Data Licence version 1.0 - https://data.gov.sg/open-data-licence",
        "attribution": "Contains information from LTA Lane Marking (GEOJSON) accessed on the date above, made "
                       "available under the terms of the Singapore Open Data Licence version 1.0.",
        "full_download_sha256": hashlib.sha256(raw).hexdigest(),
        "full_download_features": len(feats),
        "kept_codes": sorted(BUS_CODES),
        "bbox_swne": bbox,
        "kept_features": len(keep),
    })
    print(f"kept {len(keep)} of {len(feats):,} features")


if __name__ == "__main__":
    main()
