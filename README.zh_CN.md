# qemu-test

[English](README.md) | 简体中文

`qemu-test` 是一个用于运行 QEMU 来宾测试的 Python 3.11+ 库。控制端通过 OpenSSH 连接来宾，或通过 Podman 连接管理虚拟机的引擎。

```sh
uv venv --python 3.12
# Bash: source .venv/bin/activate
# PowerShell: .\.venv\Scripts\Activate.ps1
uv pip install git+https://github.com/rust-proxy/qemu-test.git
```

## 仓库检查

在仓库根目录运行以下命令。pytest 默认只运行 [tests/](tests/) 下的主机单元测试，无需配置来宾。

```sh
uv run --locked pytest -q
uv run --locked ruff check
uv run --locked ruff format --check
```

仅在维护者要求且已[准备好来宾](#从零初始化来宾)后，选择一条命令运行[来宾测试](guest/test_smoke.py)。加上 `--collect-only` 可以只列出用例，不连接来宾。

```sh
uv run --locked pytest guest -s --target windows-x64
uv run --locked pytest guest -s --target macos-x64
uv run --locked pytest guest -s --target windows-arm --volume qa-arm-base
```

两个 x64 目标默认使用[同名配置](#来宾配置与统一入口)，可用 `--profile` 更换。两者均写入 `result.json` 和 `session.json`。

- **Windows x64** 在私有差分盘上读取 QGA 版本、执行 `ver` 并确认关机。报告默认写入 `share/runs`。
- **macOS x64** 通过 SSH 以普通用户身份运行 [smoke.sh](guest/smoke.sh)，默认保持来宾运行。加上 `--shutdown` 需要配置容器，测试会检查容器退出码为 0。
- **Windows ARM64** 使用下文创建的 QATEST 基线卷的私有副本，核对运行标识和架构，并将报告写入 `result.json`。

macOS 和 ARM64 默认将报告写入 `runs/`。所有目标均可通过 `--results` 指定目录，Windows x64 要求该目录位于 `share` 内。

## 从零初始化来宾

已有来宾可以直接跳到[来宾配置与统一入口](#来宾配置与统一入口)。首次安装按目标平台选一条路径。控制端运行 Python 3.11+ 和测试代码；引擎运行 Podman 和 QEMU。两者可以在同一台 Linux 主机上。

| 来宾 | 引擎与资源 | 安装结束时应得到 |
| --- | --- | --- |
| [Windows x64](https://github.com/dockur/windows) | x86_64 Linux、KVM。上游最低为 2 GB 可用内存、32 GB 可用磁盘；本库测试时给来宾分配 3328M。 | 可以用传统 BIOS 启动、已启用 QEMU Guest Agent（QGA）的 qcow2 基线。每个用例从私有差分盘启动。 |
| [macOS x64](https://github.com/dockur/macos) | x86_64、KVM、AVX2，至少 4 GB 可用内存、32 GB 可用磁盘。上游注明 Apple 许可要求在 Apple 硬件上运行。 | 一个保留系统盘的容器，以及能从控制端非交互登录的 SSH 别名。 |
| [Windows ARM64](https://github.com/dockur/windows-arm) | ARM64 Linux 引擎可以用 KVM；其他架构上本库使用软件模拟，安装较慢。上游最低为 2 GB 可用内存、32 GB 可用磁盘，本库分配 3456M。 | 一个通过首次开机验证的 Podman 基线卷。测试时从卷的私有副本启动。 |

示例虚拟盘容量为 `64G`。规划物理空间时还要计入安装介质、镜像缓存和同时运行的副本。控制端需要 Podman CLI；SSH 来宾及远程引擎需要 OpenSSH。安装 Python 包后可运行 `qemu-test --help` 检查入口。

### 准备 Linux 引擎或 Windows 11 Podman machine

在 Linux 引擎上用运行 Podman 的账户检查 `uname -m` 和 `test -r /dev/kvm && test -w /dev/kvm`。下面使用 NAT 的安装容器还要能访问 `/dev/net/tun`，并获得 `NET_ADMIN`。硬件虚拟化需在固件中启用；引擎自身是虚拟机时，外层还要向它暴露虚拟化扩展。Windows x64 的引擎还需要 Python 3.11+，以及一个控制端与引擎都能读写的数据目录（示例为 `/srv/qa`）。

Windows 11 优先使用 Hyper-V Podman，其次使用 WSL Podman。已有 machine 时先用 `podman machine list` 和 `podman system connection list` 核对引擎。新建 Hyper-V 示例在已启用 Hyper-V 的管理员 PowerShell 中运行，CPU、内存及共享目录可按本机调整。

```powershell
$env:CONTAINERS_MACHINE_PROVIDER = 'hyperv'
New-Item -ItemType Directory -Force C:\qa | Out-Null
podman machine init --provider hyperv --cpus 4 --memory 8192 --volume "C:/qa:/srv/qa" qa-engine
Set-VMProcessor -VMName qa-engine -ExposeVirtualizationExtensions $true
Set-VMMemory -VMName qa-engine -DynamicMemoryEnabled $false -StartupBytes 8GB
podman machine start qa-engine
podman machine ssh qa-engine 'uname -m && python3 --version && test -r /dev/kvm && test -w /dev/kvm && test -w /srv/qa'
```

以下 `podman run` 安装命令在**引擎的 Bash** 中执行，Windows 上可先进入 `podman machine ssh qa-engine`。Web 控制台和来宾 SSH 仅发布到回环地址；引擎在远程 Linux 时，从控制端建立 SSH 隧道，例如 `ssh -N -L 8007:127.0.0.1:8007 -L 2222:127.0.0.1:2222 qa-engine`。Windows 安装控制台同理转发 8006。

### Windows x64：制作并验收 QGA 基线

1. 选一个未使用的安装卷名。下面使用 Windows 10、传统 BIOS 和 `pc` 机型，与本库的 [Windows 启动参数](qemu_test/dockur.py) 匹配。打开 `http://127.0.0.1:8006`，等待自动安装进入桌面。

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

2. 在 Windows 来宾检查 `Get-Service QEMU-GA`。若缺少服务或 VirtIO 串口驱动，下载并挂载 [virtio-win 稳定版 ISO](https://github.com/virtio-win/virtio-win-pkg-scripts)，安装其中适用于该系统的 AMD64 `vioserial` 驱动和 `guest-agent/qemu-ga-x86_64.msi`。在来宾管理员 PowerShell 中运行：

```powershell
Set-Service QEMU-GA -StartupType Automatic
Start-Service QEMU-GA
Get-Service QEMU-GA     # 应显示 Running
shutdown.exe /s /t 0
```

3. 在引擎等待 `podman wait qa-win-install` 输出 `0` 后导出系统盘。下面复制本次新装的单层 qcow2；先检查格式为 `qcow2` 且没有 `backing file`。若复用已有差分链，把基线与全部父盘一起放在共享目录内，保留它们的相对路径。

```bash
mkdir -p /srv/qa/images
podman run --rm -v qa-win-install:/storage:ro --entrypoint qemu-img \
  docker.io/dockurr/windows:6.06 info --backing-chain /storage/data.qcow2
# 确认是单层盘后，复制到一个新文件。
podman run --rm -v qa-win-install:/storage:ro -v /srv/qa/images:/out:z \
  --entrypoint sh docker.io/dockurr/windows:6.06 -ec \
  'test ! -e /out/base.qcow2 && cp --sparse=always /storage/data.qcow2 /out/base.qcow2'
```

4. 按下文 TOML 登记 `windows-x64`，`base = "images/base.qcow2"`。Linux 本机示例的 `share = "/srv/qa"`；上述 Windows 控制端要填 `share = "C:/qa"`、`engine_share = "/srv/qa"` 和 `machine = "qa-engine"`。引擎缓存应放在支持 POSIX 文件锁的本地文件系统上。按[仓库检查](#仓库检查)中的 Windows x64 命令验证来宾。

### macOS x64：从恢复环境安装并开启 SSH

1. 用一个新的持久卷启动安装容器。dockur 自动下载恢复环境，再由来宾从 Apple 获取其余安装文件，因此安装期间两者都需要网络。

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

2. 打开 `http://127.0.0.1:8007`，等恢复菜单出现。进入「磁盘工具」，选中**本次新建的空白虚拟系统盘**，按 GUID 分区图抹成 APFS。退出磁盘工具，选择「重新安装 macOS」并选中刚刚格式化的卷。保留同一个容器和存储卷，等待安装重启并完成首次设置。
3. 创建专用测试账户，在「系统设置 → 通用 → 共享 → 远程登录」允许该账户登录。把控制端的 SSH 公钥加入该账户的 `~/.ssh/authorized_keys`。在控制端 `~/.ssh/config` 填入以下别名，替换实际账户名，首次连接核对主机密钥，再验证非交互登录。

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

4. 将下文 `macos-x64` 示例中的 `container` 和 `shutdown_command` 启用；远程管理容器时，`connection` 填控制端能访问的 Podman 连接名。来宾内通过 `sudo visudo` 给实际测试账户授权 `qa ALL=(root) NOPASSWD: /sbin/shutdown -h now`。这条规则只用于关机，普通冒烟程序以测试账户运行。
5. 已关机的容器可先用 `qemu-test start macos-x64` 启动。按[仓库检查](#仓库检查)中的 macOS x64 命令验证来宾，需同时验证关机时加上 `--shutdown`。

### Windows ARM64：安装并验证可复制的基线卷

人工安装可以按 [dockur/windows-arm](https://github.com/dockur/windows-arm) 启动全新的 `/storage` 卷，选 `VERSION=11`，在 8006 控制台等待 Windows 桌面。要制作本库可重复测试的基线，使用 [`run_arm`](qemu_test/windows_arm.py) 的 ISO/OEM 安装流程。它会创建命名卷、在安装后重新开机验证，再从私有副本运行测试。ARM64 走 Python API，`qemu-test run` 的 `windows-overlay` profile 用于 x64。

在控制端准备 Windows 11 ARM64 Enterprise Evaluation ISO 并选择一个新卷名。[安装脚本](guest/windows_arm.py) 使用 [OEM 文件](guest/windows-arm/) 离线安装，然后重启验证。修改 OEM 文件后需新建基线。

```sh
uv run --locked python guest/windows_arm.py --iso ./windows-arm64.iso --volume qa-arm-base
```

安装与测试均可通过 `--connection` 选择 Podman 连接。安装后按[仓库检查](#仓库检查)中的 ARM64 命令单独测试私有副本。使用自定义 OEM 的项目应使用各自的基线。

## 来宾配置与统一入口

默认读取 `~/.config/qemu-test/guests.toml`（或由环境变量 `QEMU_TEST_CONFIG` 指定）。控制端通过 OpenSSH 或本地 Linux 引擎运行。实际运行 `windows-overlay` 引擎需要 Linux、Podman、KVM、Python 3.11+，以及已启用 QGA 的 x64 基线及父盘。配置中的 `engine`（OpenSSH 别名）与 `machine`（本地 Podman machine）二选一；使用远程引擎时，`engine_share` 表示同一个共享目录在引擎内的路径。`ssh` profile 复用现有 SSH，如需生命周期控制，可指定引用已有容器的 `container` 与可选 `connection`。

```toml
[guests.windows-x64]
backend = "windows-overlay"
share = "/srv/qa"
base = "images/base.qcow2"
cache = "~/.cache/qemu-test/images"
# engine 与 machine 二选一；远程引擎时配置 engine_share
# engine = "qa-engine"
# engine_share = "/mnt/qa"
# machine = "qa-engine"

[guests.macos-x64]
backend = "ssh"
host = "qa-mac"
system = "Darwin"
architecture = "x86_64"
# 如需生命周期控制，可指定已有容器与可选连接：
# container = "qa-mac-container"
# connection = "qa-engine"
# shutdown_command = ["sudo", "-n", "/sbin/shutdown", "-h", "now"]
```

SSH 账号需能无交互执行 `shutdown_command` 中的命令。配置后，`stop` 和 `run --shutdown` 等待引擎确认容器退出且退出码为 0；等待 150 秒超时会报错。省略时沿用 Podman stop。

Windows 控制端自动选择本地 Podman machine 时优先 Hyper-V，其次为 WSL。显式指定的 machine、engine 或容器连接优先。

CLI 的 `run` 保存程序结果 `result.json`。Python 调用返回结果，由消费方保存。两者都写入 `session.json`；`run --shutdown` 用于显式停止附着来宾，而 `windows-overlay` 会在运行结束后自动关机。关闭外层引擎需按用户授权单独操作。

```bash
qemu-test list
qemu-test run --results ./runs macos-x64 ./hello --version
# 对具名容器执行生命周期操作：
qemu-test start macos-x64
qemu-test status macos-x64
qemu-test stop macos-x64
```

```python
from pathlib import Path
from qemu_test import open_guest

with open_guest("windows-x64") as guest:
    result = guest.run_binary(Path("hello.exe"), ["--version"])
    # 返回 sha256、exitcode、output
```

Windows 差分盘的报告默认位于控制端 `share/runs`。指定 `results` 时选择共享目录内的路径。SSH 的报告默认位于当前目录的 `runs`。

## 通过 SSH 运行程序

准备好可用的 SSH 别名和为来宾编译的可执行文件。以下代码在来宾临时目录核验并运行程序，返回 SHA-256、退出码和合并后的标准输出与错误输出。

```python
from pathlib import Path
from qemu_test.ssh import run_binary

result = run_binary("qa-guest", Path("hello"), ["--version"], 30)
print(result["output"])
raise SystemExit(result["exitcode"])
```

控制端需要 OpenSSH 客户端。来宾需要 POSIX shell、`mktemp` 和 `sha256sum` 或 `shasum`。程序默认以 SSH 账户运行。可用 `system`、`architecture` 指定来宾系统与架构，用 `sudo=True` 请求免交互提权，用 `ssh_options` 指定端口或 SSH 配置文件。

## 在引擎上运行测试

- `qemu_test.engine.run_pytest` 接受 SSH 命令列表（例如 `["ssh", "qa-engine"]`）、共享目录、引擎上的挂载路径及 pytest 参数。引擎需要 Bash 和 uv。已有的 `qemu_test.hyperv.run_pytest` 入口可通过本机 Podman machine 连接引擎。
- `qemu_test.dockur.windows_guest` 在 Linux Podman 引擎上用 KVM 启动 Windows x64 来宾，通过 Unix socket 访问 QEMU Guest Agent。`cache_images` 使用 POSIX 文件锁缓存 qcow2 基线及父盘链。`hyperv_images` 是兼容名称。
- `qemu_test.windows_arm.run_arm` 通过选定的 Podman 连接运行 Windows ARM64 来宾。调用方提供 OEM 文件、测试产物和结果回调。安装时创建新卷，测试时从基线卷创建私有副本。ARM64 引擎使用 KVM，其他架构使用软件模拟。

已有的 `qemu_test.macos.run_binary` 入口保留 Darwin/x86_64 校验和 `sudo -n` 行为。其他架构或普通用户程序可使用上面的通用 SSH 接口。
