import time
import numpy as np
from pylsl import StreamInfo, StreamOutlet

# --- 参数配置 ---
channels = 8
srate = 250
chunk_size = 25  # 每次打包发送 25 个点 (相当于 0.1 秒的数据)

# === 黄金比例频率配置 ===
# 基于黄金比例的频率设计，避免谐波干扰
# ========================

# 关节控制频率（黄金比例分布）
joint_frequencies = [
    [8.8, 8.0],   # 舵机1 (+/-)
    [10.7, 11.8], # 舵机2 (+/-)
    [13.0, 14.3], # 舵机3 (+/-)
    [15.8, 17.4], # 舵机4 (+/-)
    [9.7, 19.2],  # 舵机5 (+/-)
    [16.6]        # 夹爪
]

# 直线运动频率（黄金比例分布）
linear_frequencies = [
    [10.7, 8.8],  # X轴 (+/-)
    [11.8, 13.0], # Y轴 (+/-)
    [9.7, 15.8],  # Z轴 (+/-)
    [14.3]        # 夹爪
]

# 模式切换频率
mode_switch_frequency = 20.5

# 所有频率列表
all_frequencies = []
for freq_pair in joint_frequencies:
    all_frequencies.extend(freq_pair)
for freq_pair in linear_frequencies:
    all_frequencies.extend(freq_pair)
all_frequencies.append(mode_switch_frequency)

# 创建 LSL 流
info = StreamInfo('MockEEG', 'EEG', channels, srate, 'float32', 'mock_eeg_123')
outlet = StreamOutlet(info)

print(f"伪造脑电 LSL 数据流已开启 (频率 {srate}Hz)...")
print("=== 黄金比例频率配置 ===")
print("关节控制:")
for i, freqs in enumerate(joint_frequencies):
    if i == 5:  # 夹爪
        print(f"  夹爪开合: {freqs[0]}Hz")
    else:
        print(f"  舵机{i+1}: 正转 {freqs[0]}Hz, 反转 {freqs[1]}Hz")
print("直线运动:")
for i, freqs in enumerate(linear_frequencies):
    axes = ['X', 'Y', 'Z', '夹爪']
    if i == 3:  # 夹爪
        print(f"  {axes[i]}开合: {freqs[0]}Hz")
    else:
        print(f"  {axes[i]}轴: 正方向 {freqs[0]}Hz, 负方向 {freqs[1]}Hz")
print(f"模式切换: {mode_switch_frequency}Hz")

# 使用严格的采样点计数器，彻底抛弃系统时间 time.time()
sample_index = 0

# 选择测试频率（可以修改这里来测试不同动作）
test_frequency = 8.8  # 默认测试舵机1正转
print(f"\n当前测试频率: {test_frequency}Hz")

while True:
    chunk = []

    # 瞬间计算出 25 个绝对精确的数据点
    for _ in range(chunk_size):
        # 严格的数学时间 t = 当前点数 / 采样率
        t = sample_index / srate

        # 制造随机底噪 (振幅5.0)
        # 生成噪声（模拟真实脑电噪声，单位：微伏 μV）
        # 正常脑电噪声标准差约为 1-5 μV
        noise = np.random.randn(channels) * 5.0  # 3μV 噪声

        # 生成指定频率的SSVEP信号（单位：微伏 μV）
        # SSVEP响应幅度通常在 5-50 μV 之间
        fake_ssvep = 20.0 * np.sin(2 * np.pi * test_frequency * t)

        sample = noise + fake_ssvep
        chunk.append(sample.tolist())

        sample_index += 1

    # 以数据块的形式一次性推入 LSL 网络，效率极高且不丢帧
    outlet.push_chunk(chunk)

    # 整体休眠 0.1 秒，Windows 能够轻松驾驭这个级别的休眠精度
    time.sleep(chunk_size / srate)
