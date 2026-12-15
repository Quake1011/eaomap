"""Build on the operator's PC. The VPS only receives a Docker archive and Compose file."""
import argparse
import base64
import getpass
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tarfile
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "output" / "release"
ARCHIVE = OUTPUT / "image.tar.gz"
COMPOSE = OUTPUT / "docker-compose.prod.yml"


def run(*args):
    subprocess.run(args, cwd=ROOT, check=True)


def prepare(context):
    for name in ("requirements.txt", "eao_snapshot.svg", "generate_eao_svg.py"):
        shutil.copyfile(ROOT / name, context / name)
    for name in ("Dockerfile", "compile_release.py"):
        shutil.copyfile(ROOT / "deploy" / name, context / name)
    for pattern in ("app/*.py", "app/templates/**/*.html", "app/templates/svg/*.tpl"):
        for file in ROOT.glob(pattern):
            dest = context / file.relative_to(ROOT)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, dest)

    text = (ROOT / "config/application.toml").read_text(encoding="utf-8")
    text = re.sub(r"(?m)^(admin_secret|internal_token|\w+_password)\s*=.*$", r'\1 = ""', text)
    text = re.sub(r"(?m)^dev\s*=.*$", "dev = false", text)
    config = tomllib.loads(text)
    if any(v for k, v in config["security"].items() if k != "default_admin_username"):
        raise ValueError("Unexpected security settings in release config")
    (context / "config").mkdir()
    (context / "config/application.toml").write_text(text, encoding="utf-8")

    static = context / "static"
    modern = ROOT / "app/static/modern"
    for file in modern.rglob("*"):
        if not file.is_file():
            continue
        if file.suffix not in {".js", ".css", ".woff2", ".svg", ".png", ".ico", ".html", ".webmanifest", ".json"}:
            raise ValueError(f"Unexpected build asset: {file.name}")
    shutil.copytree(modern, static / "modern")
    run("node", "frontend/scripts/release-assets.mjs", static)


def build():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    npm = "npm.cmd" if os.name == "nt" else "npm"
    run(npm, "--prefix", "frontend", "run", "build")
    with tempfile.TemporaryDirectory(prefix="eao-release-") as directory:
        context = Path(directory)
        prepare(context)
        run("docker", "build", "--platform=linux/amd64", "-t", "eao-map:candidate", context)
        run("docker", "image", "save", "-o", context / "image.tar", "eao-map:candidate")
        with (context / "image.tar").open("rb") as src, gzip.open(OUTPUT / "image.tmp", "wb", compresslevel=2) as dst:
            shutil.copyfileobj(src, dst, 1024 * 1024)
        (OUTPUT / "image.tmp").replace(ARCHIVE)
        shutil.copyfile(ROOT / COMPOSE.name, COMPOSE)
        print(f"Built {ARCHIVE}", flush=True)


def inspect_archive():
    # Docker Desktop uses an OCI index ID. The VPS uses the image config digest.
    with tarfile.open(ARCHIVE) as archive:
        manifest, = json.load(archive.extractfile("manifest.json"))
        digest = hashlib.sha256(archive.extractfile(manifest["Config"]).read()).hexdigest()
        for layer in manifest["Layers"]:
            with tarfile.open(fileobj=archive.extractfile(layer), mode="r|*") as files:
                for entry in files:
                    path = Path(entry.name)
                    if path.parts[:1] == ("app",) and (
                        path.suffix in {".py", ".ts", ".tsx", ".tpl", ".map"} or
                        path.name in {".env", "Dockerfile", ".git", "node_modules"}
                    ):
                        raise ValueError(f"Unexpected file in release layer: {entry.name}")
    return "sha256:" + digest


def deploy(image_id):
    import paramiko

    class HostKeyMismatch(paramiko.SSHException):
        pass

    class PinnedHost(paramiko.MissingHostKeyPolicy):
        def missing_host_key(self, client, hostname, key):
            fingerprint = base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode().rstrip("=")
            if fingerprint != "WvMG35OPBW7Zat3YI7gs/CGE4lt0THg4eHVudwxwqrY":
                raise HostKeyMismatch("Unexpected VPS host key")

    stage = "/opt/eao-map/.incoming-" + secrets.token_hex(12)
    with paramiko.SSHClient() as ssh:
        ssh.set_missing_host_key_policy(PinnedHost())
        host = "31.77.71.218"
        try:
            ssh.connect(host, username="root", timeout=12)
        except HostKeyMismatch:
            raise
        except paramiko.SSHException:
            ssh.close()
            ssh.connect(host, username="root", timeout=12, look_for_keys=False,
                        allow_agent=False, password=getpass.getpass("VPS password: "))
        ssh.get_transport().set_keepalive(20)
        with ssh.open_sftp() as sftp:
            sftp.mkdir(stage, mode=0o700)
            sftp.chdir(stage)
            try:
                checkpoint = 10

                def progress(sent, total):
                    nonlocal checkpoint
                    if total and sent * 100 >= total * checkpoint:
                        print(f"Image upload: {checkpoint}%", flush=True)
                        checkpoint += 10

                sums = []
                for file in (ARCHIVE, COMPOSE):
                    with file.open("rb") as stream:
                        sums.append(hashlib.file_digest(stream, "sha256").hexdigest())
                    print(f"Uploading {file.name}", flush=True)
                    sftp.put(str(file), file.name, callback=progress if file == ARCHIVE else None)
                command = f"bash -s -- {stage} {sums[0]} {sums[1]} {image_id}"
                with ssh.get_transport().open_session() as channel:
                    channel.set_combine_stderr(True)
                    channel.settimeout(360)
                    channel.exec_command(command)
                    channel.sendall((ROOT / "deploy/activate.sh").read_text(encoding="utf-8").encode())
                    channel.shutdown_write()
                    for line in channel.makefile("r"):
                        print(line.rstrip(), flush=True)
                    if channel.recv_exit_status():
                        raise RuntimeError("Remote deployment failed")
            finally:
                for name in ("image.tar.gz", COMPOSE.name, "previous.yml"):
                    try:
                        sftp.remove(name)
                    except FileNotFoundError:
                        pass
                sftp.rmdir(stage)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--deploy", action="store_true", help="Build and publish to the VPS")
    mode.add_argument("--publish-existing", action="store_true", help="Publish the last build")
    args = parser.parse_args()
    if not args.publish_existing:
        build()
    image = inspect_archive()
    print(f"Verified {image}", flush=True)
    if args.deploy or args.publish_existing:
        deploy(image)
