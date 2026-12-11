#!/usr/bin/env python3
"""Copy a dashboard bag with fewer messages, for shipping in the repo (bags/demo/signature).

    tools/bag_downsample.py IN_BAG OUT_BAG [--clock-hz 20] [--image-hz 1]

Keeps only the dashboard's topics (the same pattern tools/dashboard_feed.sh records), every
message of the event / state topics, /clock thinned to --clock-hz and each camera topic
(/dash/drone_k/image) to --image-hz; telemetry (/swarm/telemetry, 4 Hz) is kept whole because the
dashboard interpolates between its frames. Writes mcap, prints the sizes.
"""
import argparse
import os
import re
import shutil

import rosbag2_py

KEEP = re.compile(r'^/swarm/.*|^/dash/.*|^/gcs/(map_preview|coverage|events)$|^/clock$')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('inp')
    ap.add_argument('out')
    ap.add_argument('--clock-hz', type=float, default=20.0)
    ap.add_argument('--image-hz', type=float, default=1.0)
    a = ap.parse_args()
    rate = {'/clock': a.clock_hz}
    r = rosbag2_py.SequentialReader()
    r.open(rosbag2_py.StorageOptions(uri=a.inp, storage_id=''), rosbag2_py.ConverterOptions('', ''))
    topics = [t for t in r.get_all_topics_and_types() if KEEP.match(t.name)]
    for t in topics:
        if re.match(r'^/dash/drone_\d+/image$', t.name):
            rate[t.name] = a.image_hz
    if os.path.exists(a.out):
        shutil.rmtree(a.out)
    w = rosbag2_py.SequentialWriter()
    w.open(rosbag2_py.StorageOptions(uri=a.out, storage_id='mcap'), rosbag2_py.ConverterOptions('', ''))
    for i, t in enumerate(topics):
        w.create_topic(rosbag2_py.TopicMetadata(id=i, name=t.name, type=t.type, serialization_format='cdr'))
    names = {t.name for t in topics}
    last, n_in, n_out = {}, 0, 0
    while r.has_next():
        topic, data, ts = r.read_next()
        n_in += 1
        if topic not in names:
            continue
        hz = rate.get(topic)
        if hz and topic in last and ts - last[topic] < 1e9 / hz:
            continue
        last[topic] = ts
        w.write(topic, data, ts)
        n_out += 1
    del w
    size = lambda d: sum(os.path.getsize(os.path.join(d, f)) for f in os.listdir(d))  # noqa: E731
    print(f'BAG_DOWNSAMPLE {n_in} -> {n_out} messages, {size(a.inp) / 1e6:.1f} MB -> {size(a.out) / 1e6:.1f} MB')


if __name__ == '__main__':
    main()
