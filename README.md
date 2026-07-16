# SSVEP 脑控机械臂系统

一个面向学习、复现和二次开发的本科毕业设计开源项目。系统使用 **PsychoPy** 生成稳态视觉诱发电位（SSVEP）刺激，通过 **Lab Streaming Layer（LSL）** 对齐刺激标记与 EEG 数据，以滤波器组典型相关分析为核心完成频率识别，再把识别结果映射为机械臂 HTTP 指令。

仓库同时提供模拟 EEG 数据源，因此即使没有脑电设备或机械臂，也可以先跑通“视觉刺激 → 数据同步 → 频率识别 → 指令映射”的完整软件链路。

> [!WARNING]
> 本项目仅用于教学与研究，不是医疗器械。闪烁视觉刺激可能引发眼疲劳、头痛、恶心，或对光敏感人群造成更严重的不适。请在知情、自愿和有人看护的前提下使用；有光敏性癫痫史或相关风险的人不要参与。连接真实机械臂前，必须清空运动范围、设置限位并准备物理急停或断电措施。

## 目录

- [项目能做什么](#项目能做什么)
- [系统架构](#系统架构)
- [一次识别的完整过程](#一次识别的完整过程)
- [识别算法](#识别算法)
- [频率与动作映射](#频率与动作映射)
- [仓库结构](#仓库结构)
- [环境与硬件要求](#环境与硬件要求)
- [快速开始：无硬件演示](#快速开始无硬件演示)
- [连接真实 EEG](#连接真实-eeg)
- [连接真实机械臂](#连接真实机械臂)
- [配置、状态与快捷键](#配置状态与快捷键)
- [LSL 数据接口](#lsl-数据接口)
- [调试与排障](#调试与排障)
- [已知限制](#已知限制)
- [安全与脱敏说明](#安全与脱敏说明)
- [参考资料](#参考资料)
- [许可证](#许可证)

## 项目能做什么

- 同时显示多个不同频率的 SSVEP 闪烁目标；
- 提供关节控制和直线运动两种机械臂操作模式；
- 通过 LSL 时间戳同步视觉试次、EEG 数据和识别窗口；
- 使用 5 个子频带、2 次谐波的滤波器组 CCA 进行频率分类；
- 通过信号质量门限、置信度拒识和连续结果投票降低误触发；
- 首次运行时使用短时探测，从三套频率布局中选择较合适的一套；
- 通过共享 JSON 文件同步当前模式、步长、检测结果和界面反馈；
- 支持 `BCI_DRY_RUN` 安全演示，不向机械臂发送网络请求；
- 提供模拟 EEG、频谱分析和实时波形显示工具。

## 系统架构

```mermaid
flowchart LR
    subgraph Stimulus[刺激端]
        UI["PsychoPy 闪烁界面"]
        Marker["LSL Marker 流"]
        UI --> Marker
    end

    subgraph Acquisition[采集端]
        Real["真实 EEG + 厂商 Relay/DLL"]
        Mock["模拟 EEG"]
        EEG["LSL EEG 流"]
        Real --> EEG
        Mock --> EEG
    end

    subgraph Decoder[识别与控制端]
        Sync["按 Marker 时间戳截取 EEG"]
        Prep["预处理与质量检查"]
        FBCCA["滤波器组 CCA"]
        Vote["拒识与稳定判决"]
        Map["频率到动作映射"]
        Sync --> Prep --> FBCCA --> Vote --> Map
    end

    Marker --> Sync
    EEG --> Sync
    Map -->|"HTTP GET"| Robot["机械臂控制器"]
    Map --> State["step_values.json"]
    State --> UI
```

三个主要进程彼此独立：

1. 刺激端负责绘制界面并发送 `Markers` 流；
2. EEG 数据源负责发送 `EEG` 流，可以是真实设备桥接，也可以是模拟源；
3. 主控制器同时接收两条流，识别频率并决定是否发送机械臂命令。

`step_values.json` 是刺激端与控制器之间的轻量状态文件，不用于存储原始 EEG。

## 一次识别的完整过程

```mermaid
sequenceDiagram
    participant S as 刺激端
    participant L as LSL
    participant C as 主控制器
    participant R as 机械臂

    S->>S: 休息 3 秒
    S->>L: Trial_Start
    S->>S: 显示闪烁目标，最长 4 秒
    C->>L: 按 Trial_Start 时间戳收集 EEG
    C->>C: 预处理、质量检查、频谱检查
    C->>C: 3.5 秒后开始正式解码
    C->>C: 最近 5 次中出现 3 个相同结果才稳定
    alt 得到稳定结果
        C->>R: HTTP 控制命令（非 Dry Run）
        C->>S: 写入识别反馈
        S->>S: 反馈保持 0.8 秒后可提前结束
    else 超时或置信度不足
        C->>C: 拒绝输出，不执行动作
    end
    S->>L: Trial_End
```

正式试次最长 4 秒，试次间休息 3 秒。控制器只处理 `Trial_Start` 之后的数据，避免把上一试次或静息期数据混入当前识别窗口。识别成功后，刺激端显示约 1.5 秒反馈；满足保持条件时可提前结束当前试次。

首次使用默认状态文件时，系统会先进行频率布局探测。探测频率为 `9.7`、`11.8`、`13.0` 和 `15.8 Hz`，每个探测最长 3 秒，之间休息 0.6 秒。探测只用于选择 `low_band`、`balanced` 或 `high_band` 布局，不会执行机械臂动作。

## 识别算法

### 1. 视觉刺激

每个目标的透明度按正弦规律随时间变化：

```text
opacity(t) = 0.5 × [1 + sin(2πft)]
```

其中 `f` 是目标频率。刺激绘制依赖显示器逐帧刷新，因此显示器实际刷新率、掉帧情况、系统缩放和图形负载都会影响最终刺激质量。正式实验前应在目标电脑和显示器上验证帧率。

### 2. EEG 预处理与质量检查

控制器对试次数据依次执行：

- 若数据绝对值中位数大于 `1000`，按设备可能输出纳伏或其他大单位处理，整体乘以 `0.001`；
- 每个通道减去自身均值；
- 对 8 个通道应用权重 `[1, 1, 1, 0.7, 0.5, 0.5, 1, 1]`；
- 拒绝峰值绝对值大于 `200`、标准差小于 `0.05` 或大于 `120`、总能量小于 `0.001` 的数据；
- 检查目标频率或其谐波附近是否存在可辨识的频谱能量，局部峰底比需大于 `1.15`。

这些阈值是本项目设备和实验过程中的工程参数，不应直接视为适用于所有 EEG 设备的通用标准。

### 3. 滤波器组 CCA

`abfcca.py` 中的实现以 FBCCA 为核心：

- 采样率默认 `250 Hz`；
- 使用 5 个 Chebyshev I 型 SOS 子频带；
- 为每个候选频率生成正弦/余弦参考信号，并包含 2 次谐波；
- 优先使用零相位 `sosfiltfilt`，短数据等异常情况下退回 `sosfilt`；
- 子频带得分权重为 `n^-1.25 + 0.25`；
- 跳过刺激开始后的前 `0.14 秒`，减少视觉切换瞬态影响。

项目类名沿用 `ABFCCA`，但这里的“自适应”主要体现在系统层的频率布局探测、时间窗和稳定判决；它不等同于某篇论文中需要训练数据的完整自适应模型。

### 4. 拒识与稳定判决

单次最高分低于 `0.08` 时拒识；当第一名与第二名差距小于 `0.015` 且分数比小于 `1.12` 时同样拒识。正式控制还要求最近 5 个有效结果中至少 3 个相同，探测阶段要求最近 4 个结果中至少 2 个相同。没有稳定结果时不发送命令。

这种设计优先避免误动作，而不是追求最快输出。

## 频率与动作映射

系统有三套布局：

- `balanced`：默认布局；
- `low_band`：更偏向低频；
- `high_band`：把部分常用动作移到较高频段。

首次探测中，`9.7 Hz` 倾向选择 `low_band`，`11.8/13.0 Hz` 选择 `balanced`，`15.8 Hz` 选择 `high_band`。探测累计分数最高者生效；证据不足时回退到 `balanced`。

### 关节模式

| 动作 | `balanced` | `low_band` | `high_band` |
| --- | ---: | ---: | ---: |
| 关节 1 正向 | 8.8 Hz | 8.0 Hz | 8.0 Hz |
| 关节 1 反向 | 8.0 Hz | 8.8 Hz | 8.8 Hz |
| 关节 2 正向 | 10.7 Hz | 9.7 Hz | 11.8 Hz |
| 关节 2 反向 | 11.8 Hz | 10.7 Hz | 14.3 Hz |
| 关节 3 正向 | 13.0 Hz | 11.8 Hz | 13.0 Hz |
| 关节 3 反向 | 14.3 Hz | 13.0 Hz | 15.8 Hz |
| 关节 4 正向 | 15.8 Hz | 14.3 Hz | 17.4 Hz |
| 关节 4 反向 | 9.7 Hz | 15.8 Hz | 19.2 Hz |
| 关节 5 正向 | 17.4 Hz | 17.4 Hz | 9.7 Hz |
| 关节 5 反向 | 19.2 Hz | 19.2 Hz | 10.7 Hz |
| 夹爪开合 | 16.6 Hz | 16.6 Hz | 16.6 Hz |

### 直线模式

| 动作 | `balanced` | `low_band` | `high_band` |
| --- | ---: | ---: | ---: |
| 前进（Y+） | 11.8 Hz | 10.7 Hz | 13.0 Hz |
| 后退（Y-） | 13.0 Hz | 11.8 Hz | 14.3 Hz |
| 左移（X-） | 8.8 Hz | 8.8 Hz | 8.8 Hz |
| 右移（X+） | 10.7 Hz | 9.7 Hz | 10.7 Hz |
| 上移（Z+） | 9.7 Hz | 13.0 Hz | 11.8 Hz |
| 下移（Z-） | 15.8 Hz | 15.8 Hz | 16.6 Hz |
| 夹爪开合 | 14.3 Hz | 14.3 Hz | 15.8 Hz |

`20.5 Hz` 在所有布局中均用于切换关节/直线模式，不向机械臂发送运动指令。夹爪命令在 `0°` 和 `100°` 之间切换。

## 仓库结构

```text
.
├── 1_stimulus_lsl.py          # PsychoPy 刺激界面与 Marker 输出
├── 2_mock_eeg_lsl.py          # 8 通道、250 Hz 模拟 SSVEP 数据源
├── 3_main_bci_controller.py   # 数据同步、识别、动作映射与 HTTP 控制
├── 4_eeg_amplifier_lsl.py     # 厂商 EEGReceiver.dll 到 LSL 的桥接示例
├── abfcca.py                  # 滤波器组 CCA 解码器
├── eeg_spectrum_analyzer.py   # 实时频谱辅助工具
├── visualize_*.py             # LSL EEG 波形显示工具
├── step_values.example.json   # 可公开的状态文件模板
├── .env.example               # 环境变量示例，不会被脚本自动读取
├── requirements.txt           # Python 依赖
├── docs/
│   ├── robot-http-api.md      # 机械臂 HTTP 接口约定
│   ├── stimulus-ui-notes.md   # 刺激界面设计记录
│   └── troubleshooting-notes.md
├── LICENSE
└── README.md
```

## 环境与硬件要求

### 仅运行模拟演示

- Python 3.10（项目原开发和验证版本）；
- 安装了桌面图形环境的 Windows、Linux 或 macOS；
- 能稳定刷新的显示器。

### 连接完整硬件

- Windows 10/11；
- 8 通道、约 `250 Hz` 的 EEG 数据；
- 厂商 EEG Relay 服务与合法取得的 `EEGReceiver.dll`，或能够直接发布 LSL 的其他采集程序；
- 实现本仓库 HTTP 指令约定的 ESP8266、ESP32 或其他机械臂控制器；
- 限位、急停/断电装置和安全隔离空间。

## 快速开始：无硬件演示

以下命令使用 PowerShell。建议先以 Dry Run 跑通全链路。

### 1. 克隆并安装

```powershell
git clone https://github.com/TC-TCQKJJ/ssvep-bci-robot-arm.git
cd ssvep-bci-robot-arm

python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item step_values.example.json step_values.json
```

如果 PowerShell 阻止激活脚本，可以只在当前窗口临时调整策略：

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\.venv\Scripts\Activate.ps1
```

### 2. 选择模拟频率

打开 `2_mock_eeg_lsl.py`，修改：

```python
test_frequency = 8.8
```

`8.8 Hz` 对应默认 `balanced` 布局中的“关节 1 正向”。模拟源产生 8 通道、`250 Hz` 数据，每 `0.1 秒` 推送一批样本，叠加约 `20 μV` 的目标正弦信号和 `5 μV` 标准差的随机噪声。

### 3. 按顺序启动三个终端

终端 1：启动 EEG 模拟源。

```powershell
python 2_mock_eeg_lsl.py
```

终端 2：以安全模式启动主控制器。控制器会等待刺激端的 Marker 流。

```powershell
$env:BCI_DRY_RUN="1"
python 3_main_bci_controller.py
```

终端 3：启动视觉刺激。

```powershell
python 1_stimulus_lsl.py
```

先启动控制器、后启动刺激端可以避免错过首次布局探测的 Marker。运行后应看到：

- 模拟源持续发布 `MockEEG`；
- 控制器选择 EEG 流并等待/接收试次标记；
- 刺激窗口先完成布局探测，再进入正式界面；
- 控制器识别到稳定结果后打印映射命令；
- Dry Run 日志表明命令被跳过，不产生真实网络请求。

按刺激窗口中的 `Q` 或控制器终端中的 `Q` 退出。

## 连接真实 EEG

仓库不分发厂商 Relay、`EEGReceiver.dll` 或其他闭源二进制文件。请从设备厂商或硬件供应方合法获取，并确认许可允许本地使用。

如果使用本项目原桥接方式：

```powershell
$env:EEG_RECEIVER_DLL=".\vendor\EEGReceiver.dll"
$env:EEG_SERVER_IP="127.0.0.1"
$env:EEG_SERVER_PORT="9001"
python 4_eeg_amplifier_lsl.py
```

桥接脚本固定发布 8 通道、`250 Hz` 的 `type=EEG` 流。若使用其他品牌设备，推荐让厂商程序或自定义适配器直接发布 LSL 流；只要数据接口满足下一节的约定，就不必使用 `4_eeg_amplifier_lsl.py`。

控制器会为可用 EEG 流打分，优先选择名称中含 `amplifier` 的真实设备流，并降低 `MockEEG`/`mock` 流的优先级。调试时仍应关闭不用的数据源，避免连接错流。

## 连接真实机械臂

机械臂端需实现 [HTTP 指令协议](docs/robot-http-api.md)：

```text
GET {ESP8266_URL}?cmd={COMMAND}
```

示例：

```text
GET http://192.168.1.1/cmd?cmd=JOINT1_50
GET http://192.168.1.1/cmd?cmd=LINEARX_50
GET http://192.168.1.1/cmd?cmd=GRIPPER100
```

确认机械限位、急停和网络地址后，再关闭 Dry Run：

```powershell
$env:ESP8266_URL="http://192.168.1.1/cmd"
$env:BCI_DRY_RUN="0"
python 3_main_bci_controller.py
```

网络请求超时为 1 秒，只有 HTTP 200 被视为成功。仓库不包含来源和再发布许可未确认的机械臂套件固件；你可以根据协议自行实现安全的控制端。

## 配置、状态与快捷键

### 环境变量

| 变量 | 默认值 | 作用 |
| --- | --- | --- |
| `BCI_DRY_RUN` | 未开启 | `1`、`true` 或 `yes` 时不发送机械臂请求 |
| `ESP8266_URL` | `http://192.168.1.1/cmd` | 机械臂 HTTP 接口地址 |
| `BCI_STATE_FILE` | `step_values.json` | 主控制器使用的共享状态文件 |
| `EEG_RECEIVER_DLL` | `./vendor/EEGReceiver.dll` | 厂商 EEG 接收 DLL 路径 |
| `EEG_SERVER_IP` | `127.0.0.1` | EEG Relay 服务地址 |
| `EEG_SERVER_PORT` | `9001` | EEG Relay 服务端口 |

`.env.example` 只是配置参考，脚本不会自动加载 `.env`。请像上面的 PowerShell 示例一样设置环境变量，或在启动程序的外层工具中注入。

> 刺激端当前固定使用当前目录下的 `step_values.json`，只有主控制器读取 `BCI_STATE_FILE`。除非同时修改刺激脚本，否则请保持控制器使用默认路径，避免两端读写不同文件。

### 状态文件

首次运行前从模板复制：

```powershell
Copy-Item step_values.example.json step_values.json
```

主要字段如下：

| 字段 | 含义 |
| --- | --- |
| `mode` | `joint` 或 `linear` |
| `joint_steps` | 6 个关节/夹爪相关步长 |
| `linear_steps` | 4 个直线/夹爪相关步长 |
| `frequency_profile` | 当前频率布局 |
| `adaptation_completed` | 是否已完成首次布局探测 |
| `last_detected_freq/time` | 最近正式识别结果及时间 |
| `adaptation_detected_freq/time` | 最近探测结果及时间 |
| `fullscreen` | 是否全屏显示 |

如需重新进行布局探测，可关闭所有进程后重新复制模板，或把 `adaptation_completed` 改为 `false`。不要在多个进程运行时手工编辑状态文件。

### 快捷键

刺激窗口：

| 按键 | 功能 |
| --- | --- |
| `Q` | 退出 |
| `M` | 切换关节/直线模式 |
| `F` | 切换全屏 |
| `+` / `-` | 当前模式全部步长增减 5，范围 0–100 |

主控制器终端（Windows）：

| 按键 | 功能 |
| --- | --- |
| `Q` | 退出 |
| `+` / `-` | 当前模式全部步长增减 5 |

## LSL 数据接口

### EEG 流

| 属性 | 要求/默认值 |
| --- | --- |
| `type` | `EEG` |
| 通道数 | 当前控制器按 8 通道设计 |
| 标称采样率 | 原系统为 `250 Hz`；控制器会读取流声明值，缺失时回退到 250 |
| 数据单位 | 推荐微伏；若使用其他单位，应重新检查预处理阈值 |

真实桥接流名称为 `EEG`，`source_id` 为 `eeg_amplifier_001`；模拟流名称为 `MockEEG`，`source_id` 为 `mock_eeg_123`。

### Marker 流

刺激端发布 `type=Markers` 的字符串事件：

| Marker | 含义 |
| --- | --- |
| `Trial_Start` | 正式试次开始 |
| `Trial_End` | 正式试次结束 |
| `Adapt_Probe_Start_{frequency}` | 指定频率的布局探测开始 |
| `Adapt_Probe_End` | 布局探测结束 |

自定义刺激端时，应在实际画面翻转到刺激帧的时间点发送开始标记，并保留 LSL 时间戳。

## 调试与排障

### 辅助工具

```powershell
python eeg_spectrum_analyzer.py
python visualize_mock_eeg.py
python visualize_real_eeg.py
```

`eeg_spectrum_analyzer.py` 是早期辅助分析脚本，其中的目标频率列表不会自动跟随三套最新布局更新。它适合观察频谱和信号质量，但涉及目标标签时应以 `1_stimulus_lsl.py` 和 `3_main_bci_controller.py` 为准。

控制器启动后还会把最初一小段接收样本写入被 Git 忽略的 `eeg_lsl_inlet_debug.csv`，用于确认通道数、数值范围和数据是否变化。不要把真实被试数据提交到公开仓库。

### 常见问题

| 现象 | 优先检查 |
| --- | --- |
| 一直显示找不到 EEG 流 | 先启动模拟源或真实 EEG 桥接；确认流的 `type=EEG`；关闭遗留数据源 |
| 找到 EEG 但没有试次数据 | 主控制器应早于刺激端启动；确认存在 `type=Markers` 流 |
| 模拟数据可识别，真实 EEG 不可识别 | DLL/Relay、通道顺序、采样率、数据单位、电极接触、枕区通道和工频干扰 |
| 结果总被拒绝 | 查看信号峰值、标准差和频谱门限日志；确认模拟频率属于当前布局 |
| 频率经常识别成邻近目标 | 检查显示器刷新率/掉帧、观察距离、刺激尺寸和目标间频率间隔 |
| 识别正确但机械臂不动 | 确认 `BCI_DRY_RUN=0`、URL 可达、控制器返回 HTTP 200、命令格式一致 |
| 机械臂动作与界面不一致 | 确认刺激端和控制器使用同一状态文件、同一 `frequency_profile` |
| 已关闭模拟脚本却仍连接 MockEEG | 检查是否有其他 Python 进程仍在发布 LSL，全部关闭后重新启动 |

更完整的历史问题记录见 [排障记录](docs/troubleshooting-notes.md)，界面设计过程见 [刺激界面优化记录](docs/stimulus-ui-notes.md)。这些文档包含设计过程，若与当前代码不一致，以当前代码为准。

## 已知限制

- 当前系统按 8 通道、250 Hz 设备设计，换设备后需要重新验证通道选择、单位和阈值；
- 厂商 DLL 桥接仅适用于 Windows，且闭源依赖不随仓库分发；
- 频率识别阈值来自工程调试，尚不能替代严格的跨被试实验标定；
- 正弦刺激的实际效果受显示器刷新率、掉帧和图形环境影响；
- 状态同步依赖本地 JSON 文件，不适合多机分布式部署；
- HTTP 控制接口未包含身份认证，不应直接暴露到互联网；
- 本仓库不提供临床结论、被试数据集、完整论文或机械臂固件；
- 辅助频谱脚本的旧频率列表不会自动与当前配置同步。

## 安全与脱敏说明

公开版本已经移除或排除：

- 姓名、学号、联系方式等身份信息；
- 本机绝对路径、Wi-Fi 凭据、个人局域网配置和设备序列号；
- 原始 EEG、实验运行记录、调试 CSV 和被试相关数据；
- 完整论文、答辩材料和旧 Git 历史；
- 厂商程序、DLL、驱动和许可不明确的二进制文件；
- 来源及再发布许可未确认的机械臂套件固件。

提交 Issue 或 Pull Request 时，也请先检查日志、截图、JSON、`.env` 和数据文件，避免再次带入隐私、凭据或受限制内容。

## 参考资料

- [PsychoPy 官方文档](https://psychopy.org/documentation/)
- [PsychoPy API](https://psychopy.org/api/)
- [Lab Streaming Layer 官方仓库](https://github.com/sccn/labstreaminglayer)
- [Lab Streaming Layer 用户指南](https://labstreaminglayer.readthedocs.io/info/user_guide.html)
- Chen, X. et al. (2015). *High-speed spelling with a noninvasive brain-computer interface*. Journal of Neural Engineering, 12(4), 046008. [PubMed](https://pubmed.ncbi.nlm.nih.gov/26035476/) · [DOI](https://doi.org/10.1088/1741-2560/12/4/046008)

## 许可证

本仓库中的原创代码和文档采用 [MIT License](LICENSE)。第三方 Python 依赖、EEG 厂商软件、驱动、DLL 和机械臂套件固件适用各自许可证，本仓库不对它们进行再分发。

如果这个项目对你的课程学习、BCI 入门或硬件实验有帮助，欢迎在遵守安全、隐私和许可证要求的前提下学习、复现和改进。
