from pathlib import Path
import json
import os
import sys

payload = {
    "argv": sys.argv,
    "executable": sys.executable,
    "cwd": os.getcwd(),
    "__file__": __file__,
    "pid": os.getpid(),
    "ppid": os.getppid() if hasattr(os, "getppid") else None,
}

Path(__file__).with_name("probe_launch_context.json").write_text(
    json.dumps(payload, indent=2),
    encoding="utf-8",
)
