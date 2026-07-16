import time
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.animation as animation
from pylsl import StreamInlet, resolve_byprop

# 全局变量用于存储数据
mock_eeg_data = []
max_data_points = 500  # 最多显示500个数据点

# 接收脑电数据的函数
def receive_mock_eeg(running_flag, inlet):
    print("开始接收mock脑电数据...")

    try:
        while running_flag[0]:
            # 拉取最新的脑电数据块
            chunk, timestamps = inlet.pull_chunk(timeout=0.0)
            if chunk:
                # 保存数据用于可视化
                for sample in chunk:
                    if len(mock_eeg_data) < max_data_points:
                        mock_eeg_data.append(sample)
                    else:
                        mock_eeg_data.pop(0)
                        mock_eeg_data.append(sample)

            # 稍微休眠，防止死循环占满CPU
            time.sleep(0.02)
    except KeyboardInterrupt:
        print("接收mock脑电数据已停止")
    finally:
        print("接收mock脑电数据已关闭")

# 更新图表的函数
def update_plot(frame, lines, ax):
    if len(mock_eeg_data) > 0:
        data = np.array(mock_eeg_data)
        for i, line in enumerate(lines):
            if i < data.shape[1]:
                line.set_data(range(len(data)), data[:, i])

        # 自动调整 y 轴范围
        ax.relim()
        ax.autoscale_view()
    return lines

# 主函数
def main():
    # 运行标志
    running_flag = [True]

    # 寻找 EEG 数据流
    print("正在寻找 Mock EEG 数据流...")
    eeg_streams = resolve_byprop('type', 'EEG', timeout=1)
    print(f"找到 {len(eeg_streams)} 个 EEG 数据流")
    for i, stream in enumerate(eeg_streams):
        print(f"  流 {i+1}: {stream.name()}, 类型: {stream.type()}, ID: {stream.source_id()}")

    if not eeg_streams:
        print("没找到Mock脑电数据流！请先启动2_mock_eeg_lsl.py")
        return
    eeg_inlet = StreamInlet(eeg_streams[0])

    # 获取通道数
    channels = eeg_inlet.info().channel_count()
    print(f"找到 Mock EEG 数据流，通道数: {channels}")

    # 启动接收脑电数据的线程
    import threading
    eeg_thread = threading.Thread(target=receive_mock_eeg, args=(running_flag, eeg_inlet))
    eeg_thread.daemon = True
    eeg_thread.start()

    # 初始化图表
    fig, ax = plt.subplots(figsize=(12, 6))
    lines = []
    colors = ['r', 'g', 'b', 'c', 'm', 'y', 'k', 'orange']
    for i in range(channels):
        line, = ax.plot([], [], label=f'Channel {i+1}', color=colors[i % len(colors)])
        lines.append(line)

    ax.set_title('Mock EEG Data Visualization')
    ax.set_xlabel('Sample Index')
    ax.set_ylabel('Amplitude')
    ax.legend()
    ax.grid(True)

    # 创建动画
    ani = animation.FuncAnimation(fig, update_plot, fargs=(lines, ax), interval=100)

    try:
        plt.show()
    except KeyboardInterrupt:
        pass
    finally:
        running_flag[0] = False
        eeg_thread.join(timeout=2)

if __name__ == "__main__":
    main()
