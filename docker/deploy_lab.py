"""Isolated OmniSave lab. Run with Python 3 on the Debian Docker host."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from urllib.request import build_opener, ProxyHandler

REV = "bba9de6e8748a63af7ab9b214d5df6cd74c755cf"
NAME = "omnisave-lab-0941"
IMAGE = NAME + ":" + REV
URL = "http://127.0.0.1:8992/api/health"


def run(*args, capture=False):
    return subprocess.run(args, check=True, text=True, stdout=subprocess.PIPE if capture else None).stdout


def deploy():
    for tool in ("docker", "curl", "tar", "ss"):
        if not shutil.which(tool):
            raise SystemExit("Commande manquante : " + tool)
    os.environ.pop("DOCKER_CONTEXT", None)
    os.environ["DOCKER_HOST"] = "unix:///var/run/docker.sock"
    run("docker", "info", capture=True)
    if run("ss", "-H", "-ltn", "sport = :8992", capture=True).strip():
        raise SystemExit("Port 8992 déjà utilisé.")
    for kind in ("container", "network"):
        if NAME in run("docker", kind, "ls", *(["-a"] if kind == "container" else []),
                       "--format", "{{.Names}}" if kind == "container" else "{{.Name}}", capture=True).splitlines():
            raise SystemExit("Ressource existante, aucun remplacement : " + NAME)
    limits = ["--cap-drop=ALL", "--security-opt=no-new-privileges", "--memory=768m", "--cpus=1"]
    with tempfile.TemporaryDirectory(prefix="omnisave-lab-") as work:
        archive = str(Path(work) / "source.tar.gz")
        run("curl", "-fsSL", "--proto", "=https", "--proto-redir", "=https", "--retry", "2",
            "https://codeload.github.com/meteornv/OmniSave/tar.gz/" + REV, "-o", archive)
        run("tar", "-xzf", archive, "-C", work, "--strip-components=1", "OmniSave-" + REV + "/server")
        src = Path(work) / "server"
        run("docker", "build", "--build-arg", "GIT_SHA=" + REV, "-t", IMAGE, str(src))
        test = src / "tests" / "test_desktop_protocol.py"
        run("docker", "run", "--rm", "--network=none", *limits, "--mount",
            f"type=bind,src={test},dst=/tmp/test.py,readonly", "-e", "PYTHONPATH=/app/src",
            "-e", "OMNISAVE_DATA=/tmp/isolated", IMAGE, "python", "/tmp/test.py", "-v")
    run("docker", "network", "create", "--driver", "bridge", NAME)
    volume = run("docker", "volume", "create", "--label", "omnisave.lab=" + NAME, capture=True).strip()
    print("Volume neuf du laboratoire :", volume, flush=True)
    cid = run("docker", "run", "-d", "--name", NAME, "--network", NAME, "--restart=no",
              *limits, "--publish", "127.0.0.1:8992:8991", "--mount",
              f"type=volume,src={volume},dst=/app/data,volume-nocopy",
              "-e", "OMNISAVE_DATA=/app/data", "-e", "OMNISAVE_PORT_INTERNAL=8991", IMAGE, capture=True).strip()
    http = build_opener(ProxyHandler({}))
    for _ in range(45):
        try:
            with http.open(URL, timeout=2) as response:
                data = json.load(response)
            if (data.get("service"), data.get("status"), data.get("version")) == ("OmniSave", "online", REV):
                print("OK : laboratoire vérifié sur http://127.0.0.1:8992")
                return
        except (OSError, ValueError, AttributeError):
            pass
        time.sleep(1)
    run("docker", "stop", cid)
    raise SystemExit("Échec du contrôle de santé. Laboratoire arrêté, volume conservé.")


if __name__ == "__main__":
    deploy()
