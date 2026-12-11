# bags
Recorded runs (git-ignored). `demo/` holds the small replay bag for `./demo.sh --replay`, tracked with Git LFS.

`demo/signature` (mcap, about 30 MB): the dashboard topics of the signature demo, check run
20261211-141606 (wind after the lanes start, plain-word events; `./demo.sh`, seed 7, all
seven beats in the logs), thinned with
`tools/bag_downsample.py` (clock 20 Hz, cameras 1 Hz, telemetry and events whole). Remake it
from any `DASH_RECORD=1` run: `tools/bag_downsample.py logs/swarm/<run>/bag bags/demo/signature`.
