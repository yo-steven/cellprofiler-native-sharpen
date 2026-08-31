#!/usr/bin/env python3
"""Download real, public spheroid/organoid image sets for validating the harness.

Run this on a machine with open internet access:

    python examples/fetch_validation_data.py --dataset brain-organoid --out ./validation

Every dataset here is real microscopy. None is synthetic. Each entry records its
license and its known mismatch against the target pipeline, because the honest
answer (see docs/REPORT.md section 5) is that no public set matches the paper's
acquisition conditions and every one of these is an imperfect stand-in.
"""

import argparse
import os
import urllib.request

DATASETS = {
    "brain-organoid": {
        "url": "https://zenodo.org/records/10301912/files/data.zip?download=1",
        "filename": "brain_organoid_data.zip",
        "size_mb": 973.6,
        "md5": "53e6b41af957ac33c03b927e0fbe69aa",
        "license": "CC BY 4.0",
        "landing": "https://www.nature.com/articles/s41597-024-03330-z",
        "what": ("1400 brightfield whole-organoid images with 1400 pixel-level "
                 "binary ground-truth masks. Lab B subset is TIF, 1388x1040, "
                 "2.99 um/px, 5x."),
        "mismatch": ("~3 um/px vs ~0.6 um/px for a 10x EVOS, so objects are "
                     "3-5x smaller in pixels than the 250-3000 px range the "
                     "pipeline expects. Masks ship as .npy. Lab A half is "
                     "lossy JPEG."),
    },
    "spheroidj-bl5s": {
        "url": "https://github.com/joheras/SpheroidJ/releases/download/Datasets/BL5S.zip",
        "filename": "SpheroidJ_BL5S.zip",
        "size_mb": 44.5,
        "license": "GPL-3.0",
        "landing": "https://github.com/joheras/SpheroidJ",
        "what": "50 brightfield tumour-spheroid images, 1296x966, TIFF RGB, 5x.",
        "mismatch": "5x not 10x. Expert annotations described in the paper; "
                    "confirm they are inside the archive before relying on them.",
    },
    "spheroidj-bn10s": {
        "url": "https://github.com/joheras/SpheroidJ/releases/download/Datasets/BN10S.zip",
        "filename": "SpheroidJ_BN10S.zip",
        "size_mb": 160.0,
        "license": "GPL-3.0",
        "landing": "https://github.com/joheras/SpheroidJ",
        "what": "105 brightfield tumour-spheroid images, 1002x1004, 10x.",
        "mismatch": "ND2 format - needs Bio-Formats import before CellProfiler.",
    },
    "bbbc010": {
        "url": "https://data.broadinstitute.org/bbbc/BBBC010/BBBC010_v2_images.zip",
        "filename": "BBBC010_v2_images.zip",
        "size_mb": 70.0,
        "license": "CC0",
        "landing": "https://bbbc.broadinstitute.org/BBBC010",
        "what": "100 brightfield + GFP 16-bit TIFs, 696x520, with foreground "
                "and per-object masks.",
        "mismatch": "C. elegans worms, not spheroids. Elongated and "
                    "overlapping. Use only as a plumbing smoke test.",
    },
}


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dataset", choices=sorted(DATASETS) + ["list"],
                        default="list")
    parser.add_argument("--out", default="validation_data")
    args = parser.parse_args()

    if args.dataset == "list":
        for name, meta in DATASETS.items():
            print("%s  (%.1f MB, %s)" % (name, meta["size_mb"], meta["license"]))
            print("   what     : %s" % meta["what"])
            print("   mismatch : %s" % meta["mismatch"])
            print("   landing  : %s" % meta["landing"])
            print("")
        return 0

    meta = DATASETS[args.dataset]
    os.makedirs(args.out, exist_ok=True)
    target = os.path.join(args.out, meta["filename"])
    print("Downloading %s (%.1f MB, %s)" % (args.dataset, meta["size_mb"],
                                            meta["license"]))
    print("  from %s" % meta["url"])
    urllib.request.urlretrieve(meta["url"], target)
    print("Saved to %s" % target)
    print("")
    print("Known mismatch against the target pipeline:")
    print("  %s" % meta["mismatch"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
