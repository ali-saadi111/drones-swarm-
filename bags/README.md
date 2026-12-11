# bags
Recorded runs (git-ignored). `demo/` holds the small replay bag for `./demo.sh --replay`, tracked with Git LFS.

`demo/signature` (29.6 MB, mcap): the dashboard topics of the signature demo, official check
run 20261211-122758 (`./demo.sh`, seed 7, all seven beats in the logs), thinned with
`tools/bag_downsample.py` (clock 20 Hz, cameras 1 Hz, telemetry and events whole). Remake it
from any `DASH_RECORD=1` run: `tools/bag_downsample.py logs/swarm/<run>/bag bags/demo/signature`.
