---
name: qemu-test
description: 使用 qemu-test 的来宾配置运行仓库已有的虚拟机集成测试，核对真实来宾的程序结果、证据与关机状态。
---

从消费仓库找到测试入口、工件和断言。使用该仓库固定的 qemu-test 版本；需要独立运行单个来宾程序时，用 `qemu-test run --help` 查看参数。

用 `qemu-test list` 核对当前 inventory 中的 profile。配置来源和字段见 [qemu-test README](https://github.com/rust-proxy/qemu-test#来宾配置与统一入口)。在 Windows 上选择本地引擎时，优先使用 Hyper-V Podman，其次为 WSL Podman；复用已有来宾时核对其所在的引擎。Windows 差分盘会随会话创建并在退出时清理。SSH profile 连接已有来宾；配置了容器时可以用 `qemu-test status <profile>` 确认状态，按需用 `start` 启动。

从消费仓库运行用例并读取产出的 JSON 或 JUnit，核对实际运行的用例、退出码和关键断言。要求关机时，在最后一个共享该来宾的测试结束后用 `--shutdown` 或 `qemu-test stop <profile>`，查看 `session.json` 或引擎报告的容器状态与退出码。关闭外层引擎前确认它在本次关机范围内，并检查还有哪些来宾在使用它。
