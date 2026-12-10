# qemu-test

English | [简体中文](README.zh_CN.md)

`qemu-test` is a Python 3.11+ library for running QEMU guest tests. The controller connects to guests over OpenSSH or connects via Podman to an engine that manages the virtual machines.

```sh
uv venv --python 3.12
# Bash: source .venv/bin/activate
# PowerShell: .\.venv\Scripts\Activate.ps1
uv pip install git+https://github.com/rust-proxy/qemu-test.git
```

## Initializing guests from scratch

If you already have a guest ready, jump directly to [Guest profiles and commands](#guest-profiles-and-commands). For a first-time setup, pick a path for your target platform. The controller runs Python 3.11+ and the test code; the engine runs Podman and QEMU. Both can run on the same Linux host.

| Guest | Engine and resources | Expected result after setup |
| --- | --- | --- |
| [Windows x64](https://github.com/dockur/windows) | x86_64 Linux, KVM. Upstream minimum is 2 GB free RAM and 32 GB free disk space; this library allocates 3328M to the guest during testing. | A qcow2 base image that boots with legacy BIOS and has QEMU Guest Agent (QGA) enabled. Each test case boots from a private overlay disk. |
| [macOS x64](https://github.com/dockur/macos) | x86_64, KVM, AVX2, at least 4 GB free RAM and 32 GB free disk space. Upstream notes that Apple's license requires running on Apple hardware. | A container with a persistent system disk and an SSH alias that allows non-interactive login from the controller. |
| [Windows ARM64](https://github.com/dockur/windows-arm) | An ARM64 Linux engine can use KVM; on other architectures, this library uses software emulation, so installation is slower. Upstream minimum is 2 GB free RAM and 32 GB free disk space; this library allocates 3456M. | A Podman base volume verified on first boot. Tests boot from a private copy of the volume. |

The example virtual disk size is `64G`. When planning physical disk space, also account for installation media, image caches, and concurrently running copies. The controller requires the Podman CLI; SSH guests and remote engines require OpenSSH. After installing the Python package, you can run `qemu-test --help` to check the CLI entry point.

### Preparing a Linux engine or Windows 11 Podman machine

On a Linux engine, use the account that runs Podman to check `uname -m` and `test -r /dev/kvm && test -w /dev/kvm`. The NAT-based installation containers below also need access to `/dev/net/tun` and the `NET_ADMIN` capability. Hardware virtualization must be enabled in firmware; if the engine itself is a VM, the outer host must also expose virtualization extensions to it. The engine for Windows x64 also requires Python 3.11+ and a data directory readable and writable by both the controller and the engine (`/srv/qa` in the examples).

On Windows 11, Hyper-V Podman is preferred, followed by WSL Podman. If a machine already exists, check the engine first with `podman machine list` and `podman system connection list`. Run the new Hyper-V example below in an elevated PowerShell window with Hyper-V enabled; adjust CPU, memory, and the shared directory for your host.

```powershell
$env:CONTAINERS_MACHINE_PROVIDER = 'hyperv'
New-Item -ItemType Directory -Force C:\qa | Out-Null
podman machine init --provider hyperv --cpus 4 --memory 8192 --volume "C:/qa:/srv/qa" qa-engine
Set-VMProcessor -VMName qa-engine -ExposeVirtualizationExtensions $true
Set-VMMemory -VMName qa-engine -DynamicMemoryEnabled $false -StartupBytes 8GB
podman machine start qa-engine
podman machine ssh qa-engine 'uname -m && python3 --version && test -r /dev/kvm && test -w /dev/kvm && test -w /srv/qa'
```

Run the `podman run` installation commands below in **Bash on the engine**; on Windows, enter `podman machine ssh qa-engine` first. The web console and guest SSH are published only on the loopback address; when the engine is on a remote Linux host, establish an SSH tunnel from the controller, for example `ssh -N -L 8007:127.0.0.1:8007 -L 2222:127.0.0.1:2222 qa-engine`. Forward port 8006 similarly for the Windows installation console.

### Windows x64: building and verifying a QGA base image

1. Choose an unused installation volume name. The example below uses Windows 10, legacy BIOS, and the `pc` machine type to match this library's [Windows launch parameters](qemu_test/dockur.py). Open `http://127.0.0.1:8006` and wait for the automated installation to reach the desktop.

```bash
podman volume create qa-win-install
podman run -d --name qa-win-install \
  --device /dev/kvm \
  --device /dev/net/tun \
  --cap-add NET_ADMIN \
  -e VERSION=10 \
  -e DISK_FMT=qcow2 \
  -e DISK_SIZE=64G \
  -e MACHINE=pc \
  -e BOOT_MODE=windows_legacy \
  -e DISK_TYPE=auto \
  -e "QGA=/run/qga.sock,server=on,wait=off" \
  -p 127.0.0.1:8006:8006 \
  --stop-timeout 120 \
  -v qa-win-install:/storage \
  docker.io/dockurr/windows:6.06
```

2. Inside the Windows guest, check `Get-Service QEMU-GA`. If the service or VirtIO serial driver is missing, download and mount the [virtio-win stable ISO](https://github.com/virtio-win/virtio-win-pkg-scripts), then install the matching AMD64 `vioserial` driver and `guest-agent/qemu-ga-x86_64.msi`. Run the following in an elevated PowerShell window inside the guest:

```powershell
Set-Service QEMU-GA -StartupType Automatic
Start-Service QEMU-GA
Get-Service QEMU-GA     # Should show Running
shutdown.exe /s /t 0
```

3. On the engine, wait for `podman wait qa-win-install` to output `0` before exporting the system disk. The commands below copy the newly installed single-layer qcow2 image; first verify that the format is `qcow2` and there is no `backing file`. If reusing an existing backing chain, place the base image together with all parent disks inside the shared directory, preserving their relative paths.

```bash
mkdir -p /srv/qa/images
podman run --rm -v qa-win-install:/storage:ro --entrypoint qemu-img \
  docker.io/dockurr/windows:6.06 info --backing-chain /storage/data.qcow2
# After confirming it is a single-layer disk, copy it to a new file.
podman run --rm -v qa-win-install:/storage:ro -v /srv/qa/images:/out:z \
  --entrypoint sh docker.io/dockurr/windows:6.06 -ec \
  'test ! -e /out/base.qcow2 && cp --sparse=always /storage/data.qcow2 /out/base.qcow2'
```

4. Register `windows-x64` using the TOML below with `base = "images/base.qcow2"`. The local Linux example uses `share = "/srv/qa"`; for the Windows controller above, set `share = "C:/qa"`, `engine_share = "/srv/qa"`, and `machine = "qa-engine"`. The engine cache should reside on a local filesystem that supports POSIX file locks. Run the Python snippet below on the controller; reading the QGA version and Windows version verifies the overlay disk, serial channel, and command execution. After exiting the context, inspect `session.json` in the printed directory.

```python
from qemu_test import open_guest

with open_guest("windows-x64") as guest:
    print(guest.work, guest.info()["version"])
    result = guest.execute(r"C:\Windows\System32\cmd.exe", "/c", "ver")
    print(result["out"])
    assert result["exitcode"] == 0, result
```

### macOS x64: installing from Recovery and enabling SSH

1. Start the installation container with a new persistent volume. dockur automatically downloads the recovery environment, and the guest then fetches the remaining installation files from Apple, so both need network access during installation.

```bash
podman volume create qa-mac-storage
podman run -d --name qa-mac-container \
  --device /dev/kvm \
  --device /dev/net/tun \
  --cap-add NET_ADMIN \
  -e VERSION=15 \
  -e DISK_SIZE=64G \
  -p 127.0.0.1:8007:8006 \
  -p 127.0.0.1:2222:22 \
  --stop-timeout 120 \
  -v qa-mac-storage:/storage \
  ghcr.io/dockur/macos:3.12
```

2. Open `http://127.0.0.1:8007` and wait for the Recovery menu to appear. Open Disk Utility, select **the newly created blank virtual system disk**, and erase it as APFS with GUID Partition Map. Quit Disk Utility, choose Reinstall macOS, and select the volume you just formatted. Keep the same container and storage volume, and wait for the installer to reboot and complete initial setup.
3. Create a dedicated test account and allow it to log in under System Settings → General → Sharing → Remote Login. Add the controller's SSH public key to that account's `~/.ssh/authorized_keys`. Add the alias below to `~/.ssh/config` on the controller, replacing the username with your actual account name, verify the host key on first connection, and then verify non-interactive login.

```sshconfig
Host qa-mac
    HostName 127.0.0.1
    Port 2222
    User qa
```

```sh
ssh qa-mac 'uname -sm && sw_vers'
ssh -o BatchMode=yes qa-mac true
```

4. Uncomment `container` and `shutdown_command` in the `macos-x64` example below; when managing the container remotely, set `connection` to a Podman connection name reachable from the controller. Inside the guest, run `sudo visudo` to grant the actual test account `qa ALL=(root) NOPASSWD: /sbin/shutdown -h now`. This rule is only for shutting down the guest; regular smoke binaries run as the test account.
5. Save the two lines below as `smoke.sh` (with LF line endings) on the controller, then run the verification command. If the container is stopped, start it first with `qemu-test start macos-x64`.

```sh
#!/bin/sh
uname -sm
```

```sh
qemu-test run --shutdown --results ./runs macos-x64 ./smoke.sh
```

The output should include `Darwin x86_64`. Inspect the run output directory: the program's `exitcode` in `result.json` should be 0, and `container_exitcode` in `session.json` should also be 0. `qemu-test list` only lists configured profiles and does not substitute for this live run.

### Windows ARM64: installing and verifying a cloneable base volume

For a manual installation, follow [dockur/windows-arm](https://github.com/dockur/windows-arm) with a fresh `/storage` volume, select `VERSION=11`, and wait for the Windows desktop on the port 8006 console. To build a repeatable test base image for this library, use the ISO/OEM installation workflow in [`run_arm`](qemu_test/windows_arm.py). It creates a named volume, reboots after installation to verify it, and then runs tests from a private copy. ARM64 uses the Python API; the `windows-overlay` profile in `qemu-test run` is for x64.

Prepare a Windows 11 Enterprise Evaluation **ARM64** ISO on the controller running Python, and choose a volume name that does not exist yet. Installation uses `VERSION=11e` and the script uploads the ISO to the engine; the initial installation runs offline, and the OEM startup task writes results back to the FAT report disk. Projects that already provide matching OEM files can use their own project entry point directly. Below is a generic example that only verifies booting and architecture.

<details>
<summary>Minimal OEM files and install/re-verification commands</summary>

Prepare `oem/install.bat` and `oem/boot-task.ps1` in the current directory. The installer copies them to `C:\OEM` inside the guest. At the end of initial installation, the startup task is registered and the guest shuts down; the report disk is not attached yet at this stage.

```bat
@echo off
schtasks /Create /TN QATestRunner /SC ONSTART /RU SYSTEM /F /TR "powershell.exe -NoProfile -ExecutionPolicy Bypass -File C:\OEM\boot-task.ps1" || exit /b 1
shutdown.exe /s /t 0
```

In `boot-task.ps1`, wait for the volume labeled `QATEST` to appear, read the run identifier from `run.id`, write the result, and shut down:

```powershell
$ErrorActionPreference = 'Stop'
try {
    foreach ($attempt in 1..60) {
        $vol = Get-Volume -FileSystemLabel QATEST -ErrorAction SilentlyContinue
        if ($vol.DriveLetter) { break }
        Start-Sleep -Seconds 2
    }
    if (!$vol.DriveLetter) { throw 'Missing QATEST report disk' }
    $root = "$($vol.DriveLetter):\"
    $run = (Get-Content -LiteralPath (Join-Path $root 'run.id') -Raw).Trim()
    $report = @{run=$run; arch=$env:PROCESSOR_ARCHITECTURE} | ConvertTo-Json -Compress
    [IO.File]::WriteAllText((Join-Path $root 'result.json'), $report)
} finally {
    shutdown.exe /s /t 0
}
```

Save the script below as `arm_smoke.py` and run `python arm_smoke.py path/to/windows-arm64-eval.iso` from the directory containing `oem/`. The first run creates and verifies the base volume, then tests a private copy. Run `python arm_smoke.py` again to test a fresh copy of the existing base volume. Adjust per-phase timeouts as needed, especially under cross-architecture software emulation.

```python
import argparse
from pathlib import Path

from qemu_test.evidence import result_report
from qemu_test.windows_arm import run_arm

parser = argparse.ArgumentParser()
parser.add_argument("iso", type=Path, nargs="?")
iso = parser.parse_args().iso

def check(phase, report):
    print(phase, report["arch"], report["run"])

for image in ([iso, None] if iso else [None]):
    target = "arm-install" if image else "arm-smoke"
    with result_report(target, Path("runs")) as evidence:
        run_arm(
            connection=None, volume="qa-arm-base", iso=image,
            oem={p.name: p for p in (Path("oem/install.bat"), Path("oem/boot-task.ps1"))},
            files={}, reboots={}, label="QATEST", timeout=7200,
            evidence=evidence, on_report=check,
        )
```

Both `verify` and `test` should output `ARM64`. The library checks that the guest exits cleanly, that the run identifier in the report matches the current run, and that the guest architecture matches. The `runs` subdirectory for each invocation saves verification results and the container logs for each phase.

</details>

<a name="来宾配置与统一入口"></a>

## Guest profiles and commands

By default, configuration is loaded from `~/.config/qemu-test/guests.toml` (or the path set in the `QEMU_TEST_CONFIG` environment variable). The controller runs via OpenSSH or a local Linux engine. The `windows-overlay` backend requires Linux, Podman, KVM, Python 3.11+, and a QGA-enabled x64 base image along with any parent disks. In the configuration, set either `engine` (an OpenSSH alias) or `machine` (a local Podman machine); when using a remote engine, `engine_share` specifies the path to the same shared directory on the engine. The `ssh` profile reuses an existing SSH setup; for lifecycle control, specify `container` referencing an existing container and an optional `connection`.

```toml
[guests.windows-x64]
backend = "windows-overlay"
share = "/srv/qa"
base = "images/base.qcow2"
cache = "~/.cache/qemu-test/images"
# Choose either engine or machine; configure engine_share when using a remote engine
# engine = "qa-engine"
# engine_share = "/mnt/qa"
# machine = "qa-engine"

[guests.macos-x64]
backend = "ssh"
host = "qa-mac"
system = "Darwin"
architecture = "x86_64"
# For lifecycle control, specify an existing container and an optional connection:
# container = "qa-mac-container"
# connection = "qa-engine"
# shutdown_command = ["sudo", "-n", "/sbin/shutdown", "-h", "now"]
```

The SSH account must be able to execute the command in `shutdown_command` non-interactively. Once configured, `stop` and `run --shutdown` wait for the engine to confirm that the container exited with exit code 0, and fail if it times out after 150 seconds. When omitted, Podman stop is used instead.

When a Windows controller automatically selects a local Podman machine, it prefers Hyper-V first, then WSL. An explicitly specified machine, engine, or container connection takes precedence.

The CLI `run` command saves the program result to `result.json`. Python calls return the result for the caller to save. Both write `session.json`; `run --shutdown` explicitly stops an attached guest, whereas `windows-overlay` shuts down automatically after the run completes. Shutting down the outer engine must be performed separately as authorized by the user.

```bash
qemu-test list
qemu-test run --results ./runs macos-x64 ./hello --version
# Perform lifecycle operations on a named container:
qemu-test start macos-x64
qemu-test status macos-x64
qemu-test stop macos-x64
```

```python
from pathlib import Path
from qemu_test import open_guest

with open_guest("windows-x64") as guest:
    result = guest.run_binary(Path("hello.exe"), ["--version"])
    # Returns sha256, exitcode, and output
```

Reports for Windows overlay disks are written to `share/runs` on the controller by default. When specifying `results`, choose a path inside the shared directory. Reports for SSH guests default to `runs` in the current directory.

## Running binaries over SSH

Prepare a working SSH alias and an executable compiled for the guest. The code below verifies and runs the binary in a temporary directory on the guest, returning its SHA-256 digest, exit code, and combined standard output and standard error.

```python
from pathlib import Path
from qemu_test.ssh import run_binary

result = run_binary("qa-guest", Path("hello"), ["--version"], 30)
print(result["output"])
raise SystemExit(result["exitcode"])
```

The controller requires an OpenSSH client. The guest requires a POSIX shell, `mktemp`, and either `sha256sum` or `shasum`. Binaries run as the SSH user by default. Use `system` and `architecture` to specify the guest OS and architecture, `sudo=True` to request non-interactive privilege escalation, and `ssh_options` to specify a port or SSH config file.

## Running tests on the engine

- `qemu_test.engine.run_pytest` accepts an SSH command list (for example, `["ssh", "qa-engine"]`), a shared directory, its mount path on the engine, and pytest arguments. The engine requires Bash and uv. The existing `qemu_test.hyperv.run_pytest` entry point can connect to the engine via a local Podman machine.
- `qemu_test.dockur.windows_guest` starts a Windows x64 guest with KVM on a Linux Podman engine and accesses the QEMU Guest Agent over a Unix socket. `cache_images` caches the qcow2 base image and its backing chain using POSIX file locks. `hyperv_images` is a compatibility alias.
- `qemu_test.windows_arm.run_arm` runs a Windows ARM64 guest over the selected Podman connection. The caller provides OEM files, test artifacts, and a result callback. Installation creates a new volume, while testing creates a private copy from the base volume. ARM64 engines use KVM; other architectures use software emulation.

The existing `qemu_test.macos.run_binary` entry point preserves Darwin/x86_64 validation and `sudo -n` behavior. For other architectures or unprivileged user binaries, use the generic SSH interface above.
