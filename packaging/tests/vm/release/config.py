"""Build test configurations from the matching shipped hook defaults."""

import json
import sys
from pathlib import Path

mode, hooks = sys.argv[1:]
if mode == "old":
    config = json.loads(Path("lab-cgroups.json").read_text())
    groups = config["cgroup"]
    groups["cpu"] = {
        "enabled": True,
        "enforce_per_period_quota": True,
        "cfs_period_us": 100000,
        "cfs_quota_fudge_factor": 1.0,
    }
    groups["cpuacct"]["enabled"] = True
    groups["cpuset"].update(enabled=True, mem_fences=True)
    groups["devices"]["allow"].append("c 4:66 r")
elif mode in ("host", "numa"):
    config = json.loads((Path(hooks) / "pbs_cgroups_v2.CF").read_text())
    config["publish_resources"] = True
    groups = config["cgroup"]
    groups["devices"]["enabled"] = True
    if mode == "host":
        groups["devices"]["allow"] = ["c 4:66 r"]
        groups["memory"]["reserve_amount"] = "128MB"
        groups["memsw"]["enabled"] = True
    else:
        config["vnode_per_numa_node"] = True
        groups["cpuset"]["mem_fences"] = True
else:
    raise ValueError(mode)
Path(mode + ".CF").write_text(json.dumps(config))
