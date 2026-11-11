"""Download the OpenStreetMap extract for the study area from the Overpass API.

The extract is committed (gzip) so that the network can be rebuilt offline; this script is only needed to
refresh it. ``out body`` is used, so the file carries no contributor names or edit timestamps.
OpenStreetMap data is (c) OpenStreetMap contributors, available under the Open Database Licence (ODbL).

    python -m sgbp.fetch_osm            # writes data/osm/study_area.osm.xml.gz and data/osm/manifest.json
"""
import datetime as dt
import gzip
import hashlib
import re
import urllib.parse
import urllib.request

from .paths import CONFIG, OSM, load_json, write_json

MIRRORS = ("https://overpass-api.de/api/interpreter",
           "https://overpass.private.coffee/api/interpreter",
           "https://overpass.kumi.systems/api/interpreter")
HIGHWAYS = ("motorway|motorway_link|trunk|trunk_link|primary|primary_link|secondary|secondary_link|"
            "tertiary|tertiary_link|unclassified|residential")


def query(bbox):
    s, w, n, e = bbox
    return (f'[out:xml][timeout:180][bbox:{s},{w},{n},{e}];\n'
            f'(way["highway"~"^({HIGHWAYS})$"];\n'
            f' node["highway"="traffic_signals"];\n'
            f' node["highway"="bus_stop"];\n'
            f' node["public_transport"="platform"]["bus"="yes"];);\n'
            f'(._;>;);\nout body;\n')


def main():
    study = load_json(CONFIG / "study_area.json")
    q = query(study["bbox_swne"])
    body, used = None, None
    for url in MIRRORS:
        req = urllib.request.Request(url, data=urllib.parse.urlencode({"data": q}).encode(),
                                     headers={"User-Agent": "sg-bus-priority-sumo (research; github.com/LUOaini1213)"})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                body, used = r.read(), url
            break
        except OSError as exc:  # HTTPError and URLError are both OSError
            print(f"{url}: {exc}")
    if body is None:
        raise SystemExit("all Overpass mirrors failed")
    text = body.decode("utf-8")
    m = re.search(r'osm_base="([^"]+)"', text)
    OSM.mkdir(parents=True, exist_ok=True)
    out = OSM / "study_area.osm.xml.gz"
    with gzip.GzipFile(out, "wb", mtime=0) as f:
        f.write(body)
    write_json(OSM / "manifest.json", {
        "source": "OpenStreetMap via Overpass API (" + used + ")",
        "licence": "ODbL 1.0 - (c) OpenStreetMap contributors - https://www.openstreetmap.org/copyright",
        "retrieved_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "osm_base": m.group(1) if m else None,
        "bbox_swne": study["bbox_swne"],
        "query": q,
        "file": "data/osm/study_area.osm.xml.gz",
        "sha256_uncompressed": hashlib.sha256(body).hexdigest(),
        "bytes_uncompressed": len(body),
    })
    print(f"{out.name}: {len(body):,} bytes, osm_base={m.group(1) if m else '?'}")


if __name__ == "__main__":
    main()
