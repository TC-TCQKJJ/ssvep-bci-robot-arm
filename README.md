# SSVEP 脑控机械臂系统

一个面向学习与复现的本科毕业设计开源版本：使用 PsychoPy 生成 SSVEP 视觉刺激，通过 Lab Streaming Layer（LSL）同步刺激标记与 EEG 数据，使用自适应滤波器组典型相关分析（ABFCCA）识别注视频率，再通过 HTTP 指令控制机械臂。

本仓库已经移除姓名、学号、本机路径、实验运行记录、原始 EEG 数据、厂商程序与无明确再发布许可证的二进制文件。完整论文、答辩材料和旧 Git 历史也不在公开版中。

> 本项目仅用于教学与研究，不是医疗器械。视觉闪烁可能诱发不适或光敏性癫痫；机械臂调试前应清空运动范围、设置限位并准备断电措施。

## 系统流程

```mermaid
flowchart LR
    A["PsychoPy 视觉刺激"] -->|Markers| B["LSL 时间同步"]
    C["真实 EEG 或模拟 EEG"] -->|EEG stream| B
    B --> D["ABFCCA 频率识别"]
    D --> E["稳定性判决与模式映射"]
    E -->|HTTP GET| F["机械臂控制器"]
```

## 目录

| 文件 | 作用 |
| --- | --- |
| `1_stimulus_lsl.py` | 显示视觉刺激并发送试次标记 |
| `2_mock_eeg_lsl.py` | 生成可控频率的模拟 SSVEP 数据 |
| `3_main_bci_controller.py` | 接收 LSL、完成识别并发送机械臂指令 |
| `4_eeg_amplifier_lsl.py` | 将特定厂商 EEG 接收 DLL 桥接到 LSL |
| `abfcca.py` | ABFCCA 解码器 |
| `eeg_spectrum_analyzer.py` | EEG 频谱与信号质量分析 |
| `visualize_*.py` | 实时查看 LSL EEG 波形 |
| `docs/` | 界面优化记录、排障记录和机械臂接口说明 |

## 环境要求

- Windows 10/11（真实 EEG 桥接依赖 Windows DLL；模拟流程可在其他系统运行）
- Python 3.10（原开发与验证环境）
- 支持稳定刷新率的显示器
- 可选：8 通道 EEG 设备、ESP8266/ESP32 机械臂控制器

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item step_values.example.json step_values.json
```

## 先运行无硬件演示

建议先用模拟 EEG 和安全演示模式验证整条软件链路。

终端 1：

```powershell
python 2_mock_eeg_lsl.py
```

终端 2：

```powershell
python 1_stimulus_lsl.py
```

终端 3：

```powershell
$env:BCI_DRY_RUN="1"
python 3_main_bci_controller.py
```

`2_mock_eeg_lsl.py` 中的 `test_frequency` 用于选择模拟动作频率。演示模式仍会完成识别和指令映射，但不会向机械臂发送网络请求。

## 连接真实设备

### EEG

厂商接收软件和 `EEGReceiver.dll` 未随仓库分发。请从设备厂商或硬件供应方合法取得文件，将 DLL 放到 `vendor/EEGReceiver.dll`，并先启动厂商 EEG Relay 服务：

```powershell
$env:EEG_RECEIVER_DLL=".\vendor\EEGReceiver.dll"
$env:EEG_SERVER_IP="127.0.0.1"
$env:EEG_SERVER_PORT="9001"
python 4_eeg_amplifier_lsl.py
```

如果使用其他 EEG 设备，只需向 LSL 发布 `type=EEG`、8 通道、250 Hz 的数据流；也可按自己的设备参数修改桥接脚本。

### 机械臂

机械臂侧需要实现 [HTTP 指令协议](docs/robot-http-api.md)。确认限位和急停措施后关闭演示模式：

```powershell
$env:BCI_DRY_RUN="0"
$env:ESP8266_URL="http://192.168.1.1/cmd"
python 3_main_bci_controller.py
```

不要把真实 Wi-Fi 密码、个人局域网地址或设备序列号提交到仓库；本地配置请使用环境变量。

## 频率与动作

系统包含 `balanced`、`low_band` 和 `high_band` 三套频率配置，并在关节模式、直线模式之间切换。具体映射以 `3_main_bci_controller.py` 的 `profile_command_maps` 为准；刺激端会读取共享的 `step_values.json` 保持配置同步。

## 排障

- 找不到 EEG 流：先运行模拟源或真实 EEG 桥接，再启动控制器。
- 识别结果不稳定：检查显示器刷新率、刺激频率误差、电极接触、枕区通道和工频干扰。
- 真实 EEG 失败但模拟源正常：优先检查 DLL/Relay、通道顺序、采样率、数据单位和 LSL 时间戳。
- 更完整的实验记录见 [排障记录](docs/troubleshooting-notes.md) 和 [刺激界面优化记录](docs/stimulus-ui-notes.md)。

## 许可证

本仓库中的原创代码和文档采用 [MIT License](LICENSE)。第三方依赖、EEG 厂商软件和机械臂套件固件适用各自的许可证，本仓库不对它们进行再分发。
