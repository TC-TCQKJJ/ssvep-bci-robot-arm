import numpy as np
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation
from pylsl import StreamInlet, resolve_byprop
import scipy.signal as signal

class EEGRealTimeDecoder:
    def __init__(self, fs=250, buffer_duration=4.0, refresh_rate=20):
        """
        实时脑电解码可视化分析器
        :param fs: 采样率
        :param buffer_duration: 缓冲区时长（与主控制器一致）
        :param refresh_rate: 刷新频率
        """
        self.fs = fs
        self.buffer_duration = buffer_duration
        self.buffer_size = int(fs * buffer_duration)
        self.refresh_rate = refresh_rate

        # 目标频率（与BCI系统一致）
        self.target_freqs = np.array([8.0, 9.2, 10.0, 10.7, 11.8, 13.0, 14.3, 15.0, 16.7, 20.0])
        self.num_freqs = len(self.target_freqs)

        # 初始化数据缓冲区
        self.eeg_buffer = np.zeros((8, 0))  # 动态增长的缓冲区
        self.max_buffer_size = int(buffer_duration * fs)

        # 解码状态
        self.current_decision = None
        self.confidence_history = []
        self.decision_history = []

        # 初始化ABFCCA参数（与主控制器一致）
        self._init_abfcca()

        # 初始化图形
        self._init_plot()

    def _init_abfcca(self):
        """初始化ABFCCA参数（与abfcca.py一致）"""
        self.num_bands = 7
        self.num_harmonics = 6

        # FBCCA权重
        self.weights = np.array([(n)**(-1.25) + 0.25 for n in range(1, self.num_bands + 1)])

        # 滤波器组（与主控制器一致，40Hz低通）
        self.filter_banks = []
        for i in range(1, self.num_bands + 1):
            low_cut = max(4.0, i * 4.0)
            high_cut = min(45.0, self.fs / 2 - 1)
            b, a = signal.cheby1(N=4, rp=1, Wn=[low_cut/(self.fs/2), high_cut/(self.fs/2)], btype='bandpass')
            self.filter_banks.append((b, a))

        # 保存滤波后的数据用于可视化
        self.filtered_eeg = None

    def _init_plot(self):
        """初始化可视化界面"""
        self.fig = plt.figure(figsize=(18, 12))
        self.fig.suptitle('📡 SSVEP BCI 实时解码分析器 - 滤波前后对比', fontsize=16, fontweight='bold')

        # 1. 原始时域波形（左上）
        self.ax_time_raw = self.fig.add_subplot(3, 4, 1)
        self.time_line_raw, = self.ax_time_raw.plot([], [], lw=1, color='blue', label='Raw EEG')
        self.ax_time_raw.set_xlabel('Time (s)')
        self.ax_time_raw.set_ylabel('Amplitude (μV)')
        self.ax_time_raw.set_title('1. Raw EEG (Ch1)')
        self.ax_time_raw.set_xlim(0, 2.0)
        self.ax_time_raw.set_ylim(-500, 500)
        self.ax_time_raw.grid(True)
        self.ax_time_raw.legend()

        # 2. 滤波后时域波形（右上）
        self.ax_time_filtered = self.fig.add_subplot(3, 4, 2)
        self.time_line_filtered, = self.ax_time_filtered.plot([], [], lw=1, color='red', label='Filtered')
        self.ax_time_filtered.set_xlabel('Time (s)')
        self.ax_time_filtered.set_ylabel('Amplitude (μV)')
        self.ax_time_filtered.set_title('2. Filtered EEG (Ch1)')
        self.ax_time_filtered.set_xlim(0, 2.0)
        self.ax_time_filtered.set_ylim(-100, 100)
        self.ax_time_filtered.grid(True)
        self.ax_time_filtered.legend()

        # 3. 原始频谱图（左中）
        self.ax_freq_raw = self.fig.add_subplot(3, 4, 5)
        self.freq_line_raw, = self.ax_freq_raw.plot([], [], lw=2, color='blue', label='Raw')
        self.ax_freq_raw.set_xlabel('Frequency (Hz)')
        self.ax_freq_raw.set_ylabel('Power (dB)')
        self.ax_freq_raw.set_title('3. Raw Power Spectrum')
        self.ax_freq_raw.set_xlim(0, 50)
        self.ax_freq_raw.set_ylim(-80, 0)
        self.ax_freq_raw.grid(True)
        self.ax_freq_raw.legend()

        # 标记目标频率
        for freq in self.target_freqs:
            self.ax_freq_raw.axvline(x=freq, color='red', linestyle='--', alpha=0.5)
            if freq <= 50:
                self.ax_freq_raw.text(freq, -75, f'{freq}', fontsize=7, color='red')

        # 4. 滤波后频谱图（右中）
        self.ax_freq_filtered = self.fig.add_subplot(3, 4, 6)
        self.freq_line_filtered, = self.ax_freq_filtered.plot([], [], lw=2, color='red', label='Filtered')
        self.ax_freq_filtered.set_xlabel('Frequency (Hz)')
        self.ax_freq_filtered.set_ylabel('Power (dB)')
        self.ax_freq_filtered.set_title('4. Filtered Power Spectrum')
        self.ax_freq_filtered.set_xlim(0, 50)
        self.ax_freq_filtered.set_ylim(-80, 0)
        self.ax_freq_filtered.grid(True)
        self.ax_freq_filtered.legend()

        # 标记目标频率
        for freq in self.target_freqs:
            self.ax_freq_filtered.axvline(x=freq, color='red', linestyle='--', alpha=0.5)
            if freq <= 50:
                self.ax_freq_filtered.text(freq, -75, f'{freq}', fontsize=7, color='red')

        # 5. 滤波前后对比频谱图（中下）
        self.ax_freq_compare = self.fig.add_subplot(3, 4, 9)
        self.freq_line_compare_raw, = self.ax_freq_compare.plot([], [], lw=1.5, color='blue', alpha=0.6, label='Raw')
        self.freq_line_compare_filtered, = self.ax_freq_compare.plot([], [], lw=1.5, color='red', alpha=0.6, label='Filtered')
        self.ax_freq_compare.set_xlabel('Frequency (Hz)')
        self.ax_freq_compare.set_ylabel('Power (dB)')
        self.ax_freq_compare.set_title('5. Spectrum Comparison')
        self.ax_freq_compare.set_xlim(0, 30)
        self.ax_freq_compare.set_ylim(-60, 0)
        self.ax_freq_compare.grid(True)
        self.ax_freq_compare.legend()

        # 6. 置信度条形图（右上）
        self.ax_conf = self.fig.add_subplot(3, 4, 3)
        self.conf_bars = self.ax_conf.bar(self.target_freqs, np.zeros(self.num_freqs),
                                         width=0.4, color='purple', alpha=0.7)
        self.ax_conf.set_xlabel('Target Frequency (Hz)')
        self.ax_conf.set_ylabel('Confidence')
        self.ax_conf.set_title('6. Frequency Confidence')
        self.ax_conf.set_xlim(6, 22)
        self.ax_conf.set_ylim(0, 1)
        self.ax_conf.grid(True)

        # 7. 解码决策历史（右中）
        self.ax_history = self.fig.add_subplot(3, 4, 7)
        self.history_line, = self.ax_history.plot([], [], lw=2, marker='o', color='green')
        self.ax_history.set_xlabel('Time (s)')
        self.ax_history.set_ylabel('Detected Frequency (Hz)')
        self.ax_history.set_title('7. Detection History')
        self.ax_history.set_xlim(0, 10)
        self.ax_history.set_ylim(7, 21)
        self.ax_history.grid(True)
        # 添加水平线标记目标频率
        for freq in self.target_freqs:
            self.ax_history.axhline(y=freq, color='red', linestyle=':', alpha=0.3)

        # 8. 当前决策显示（右下）
        self.ax_decision = self.fig.add_subplot(3, 4, 10)
        self.decision_text = self.ax_decision.text(0.5, 0.5, '等待数据...',
                                                  fontsize=24, ha='center', va='center')
        self.ax_decision.set_title('8. Current Decision')
        self.ax_decision.set_xlim(0, 1)
        self.ax_decision.set_ylim(0, 1)
        self.ax_decision.axis('off')

        # 9. 信号质量指标（右下）
        self.ax_quality = self.fig.add_subplot(3, 4, 11)
        self.quality_bars = self.ax_quality.bar(['Max', 'STD', 'Offset', 'Energy'],
                                               [1, 1, 1, 1],
                                               color=['red', 'orange', 'blue', 'green'])
        self.quality_bars_labels = ['Max', 'STD', 'Offset', 'Energy']
        self.ax_quality.set_ylabel('Normalized Value')
        self.ax_quality.set_title('9. Signal Quality')
        self.ax_quality.set_ylim(0, 1.2)
        self.ax_quality.grid(True)

        # 10. 滤波器组响应（右上）
        self.ax_filter_response = self.fig.add_subplot(3, 4, 4)
        self.filter_responses = []
        for i, (b, a) in enumerate(self.filter_banks):
            w, h = signal.freqz(b, a, fs=self.fs)
            line, = self.ax_filter_response.plot(w, 20 * np.log10(np.abs(h)),
                                                 lw=1, alpha=0.7, label=f'Band {i+1}')
            self.filter_responses.append(line)
        self.ax_filter_response.set_xlabel('Frequency (Hz)')
        self.ax_filter_response.set_ylabel('Magnitude (dB)')
        self.ax_filter_response.set_title('10. Filter Bank Response')
        self.ax_filter_response.set_xlim(0, 50)
        self.ax_filter_response.set_ylim(-40, 10)
        self.ax_filter_response.grid(True)
        self.ax_filter_response.legend(fontsize=6)

        # 11. 滤波前后波形对比（右下）
        self.ax_wave_compare = self.fig.add_subplot(3, 4, 8)
        self.wave_line_raw, = self.ax_wave_compare.plot([], [], lw=1, color='blue', alpha=0.6, label='Raw')
        self.wave_line_filtered, = self.ax_wave_compare.plot([], [], lw=1, color='red', alpha=0.6, label='Filtered')
        self.ax_wave_compare.set_xlabel('Time (s)')
        self.ax_wave_compare.set_ylabel('Amplitude (μV)')
        self.ax_wave_compare.set_title('11. Waveform Comparison')
        self.ax_wave_compare.set_xlim(0, 0.5)
        self.ax_wave_compare.set_ylim(-100, 100)
        self.ax_wave_compare.grid(True)
        self.ax_wave_compare.legend()

        plt.subplots_adjust(hspace=0.3, wspace=0.25)

    def _generate_reference_signals(self, num_samples):
        """生成参考信号"""
        t_vec = np.arange(num_samples) / self.fs
        Y = np.zeros((self.num_freqs, 2 * self.num_harmonics, num_samples))
        for i, freq in enumerate(self.target_freqs):
            for h in range(self.num_harmonics):
                Y[i, 2*h, :] = np.sin(2 * np.pi * freq * (h + 1) * t_vec)
                Y[i, 2*h+1, :] = np.cos(2 * np.pi * freq * (h + 1) * t_vec)
        return Y

    def _custom_cca(self, X, Y):
        """CCA计算"""
        X = X - np.mean(X, axis=1, keepdims=True)
        Y = Y - np.mean(Y, axis=1, keepdims=True)
        Qx, _ = np.linalg.qr(X.T)
        Qy, _ = np.linalg.qr(Y.T)
        U, S, Vt = np.linalg.svd(Qx.T @ Qy)
        return S[0]

    def _fbcca(self, eeg_data):
        """FBCCA解码（与abfcca.py一致）"""
        num_channels, num_samples = eeg_data.shape
        Y = self._generate_reference_signals(num_samples)

        fbcca_rho = np.zeros(self.num_freqs)

        # 保存第一个子带滤波后的数据用于可视化
        self.filtered_eeg = None

        for i, (b, a) in enumerate(self.filter_banks):
            min_samples = 3 * max(len(b), len(a))

            if num_samples >= min_samples:
                filtered_eeg = signal.filtfilt(b, a, eeg_data, axis=1)
            else:
                filtered_eeg = eeg_data

            # 保存第一个子带的滤波结果用于可视化
            if i == 0:
                self.filtered_eeg = filtered_eeg

            rho_band = np.zeros(self.num_freqs)
            for j in range(self.num_freqs):
                rho_band[j] = self._custom_cca(filtered_eeg, Y[j])

            fbcca_rho += self.weights[i] * (rho_band ** 2)

        return fbcca_rho

    def _check_signal_quality(self, eeg_matrix):
        """检查信号质量（与主控制器一致）"""
        # 1. 检查最大值
        max_val = np.max(np.abs(eeg_matrix))
        max_ok = max_val <= 500

        # 2. 检查标准差
        signal_std = np.std(eeg_matrix)
        std_ok = 1.0 <= signal_std <= 200

        # 3. 检查偏置
        max_offset = np.max(np.abs(np.mean(eeg_matrix, axis=1)))
        offset_ok = max_offset <= 200

        # 4. 检查能量
        signal_energy = np.sum(eeg_matrix ** 2) / eeg_matrix.size
        energy_ok = signal_energy >= 1.0

        # 归一化值（用于显示）
        max_norm = min(max_val / 500, 1.0)
        std_norm = np.clip(signal_std / 100, 0, 1.0)
        offset_norm = min(max_offset / 200, 1.0)
        energy_norm = min(signal_energy / 100, 1.0)

        return (max_ok and std_ok and offset_ok and energy_ok,
                [max_norm, std_norm, offset_norm, energy_norm])

    def _decode(self):
        """执行解码（与主控制器逻辑一致）"""
        if self.eeg_buffer.shape[1] < int(0.5 * self.fs):
            return None, None

        # 通道加权（与主控制器一致）
        channel_weights = np.array([1.0, 1.0, 1.0, 0.7, 0.5, 0.5, 1.0, 1.0])
        eeg_weighted = self.eeg_buffer * channel_weights.reshape(-1, 1)

        # 信号质量检查
        quality_ok, quality_values = self._check_signal_quality(eeg_weighted)
        self.last_quality = quality_values

        if not quality_ok:
            return None, None

        # 使用最近2秒数据进行解码
        if self.eeg_buffer.shape[1] >= int(2.0 * self.fs):
            decode_data = eeg_weighted[:, -int(2.0 * self.fs):]
        else:
            decode_data = eeg_weighted

        # 计算FBCCA特征
        fbcca_features = self._fbcca(decode_data)

        # Softmax归一化（置信度）
        confidences = np.exp(fbcca_features) / np.sum(np.exp(fbcca_features))

        # 置信度检查（与abfcca.py一致）
        max_confidence = np.max(confidences)
        if max_confidence >= 0.3:  # 置信度阈值
            sorted_probs = np.sort(confidences)[::-1]
            if len(sorted_probs) >= 2:
                gap = sorted_probs[0] - sorted_probs[1]
                if gap >= 0.1:  # 峰值差距阈值
                    target_idx = np.argmax(confidences)
                    return self.target_freqs[target_idx], confidences

        return None, confidences

    def connect_lsl(self):
        """连接到LSL数据流"""
        print("🔍 正在寻找 EEG 数据流...")
        streams = resolve_byprop('type', 'EEG', timeout=5)
        if not streams:
            raise RuntimeError("没找到 EEG 数据流！")

        self.inlet = StreamInlet(streams[0])
        self.fs = int(self.inlet.info().nominal_srate()) or 250
        self.buffer_size = int(self.fs * self.buffer_duration)

        print(f"✅ 已连接到 EEG 流，采样率: {self.fs}Hz")
        print("📊 开始实时解码...")

    def update_plot(self, frame):
        """实时更新可视化"""
        try:
            # 获取数据（设置10ms超时，确保能获取到数据）
            sample, timestamp = self.inlet.pull_sample(timeout=0.01)
            if sample:
                # 添加到缓冲区
                new_sample = np.array(sample[:8]).reshape(-1, 1)
                self.eeg_buffer = np.column_stack([self.eeg_buffer, new_sample])

                # 限制缓冲区大小
                if self.eeg_buffer.shape[1] > self.max_buffer_size:
                    self.eeg_buffer = self.eeg_buffer[:, -self.max_buffer_size:]

                # --- 更新原始时域波形 ---
                display_len = int(min(2.0 * self.fs, self.eeg_buffer.shape[1]))
                time_axis = np.linspace(0, 2.0, display_len)
                self.time_line_raw.set_data(time_axis, self.eeg_buffer[0, -display_len:])

                # --- 更新滤波后时域波形 ---
                if self.filtered_eeg is not None and self.filtered_eeg.shape[1] >= display_len:
                    self.time_line_filtered.set_data(time_axis, self.filtered_eeg[0, -display_len:])
                else:
                    self.time_line_filtered.set_data([], [])

                # --- 更新原始频谱图 ---
                if self.eeg_buffer.shape[1] >= int(1.0 * self.fs):
                    signal_data_raw = self.eeg_buffer[0, -int(1.0 * self.fs):]
                    signal_data_raw = signal_data_raw - np.mean(signal_data_raw)
                    window = np.hanning(len(signal_data_raw))
                    fft_result_raw = np.fft.fft(signal_data_raw * window)

                    n_samples = len(signal_data_raw)
                    freq_bins = np.fft.fftfreq(n_samples, 1/self.fs)
                    positive_mask = freq_bins >= 0

                    spectrum_raw = np.abs(fft_result_raw[positive_mask])
                    spectrum_db_raw = 20 * np.log10(spectrum_raw / np.max(spectrum_raw))
                    self.freq_line_raw.set_data(freq_bins[positive_mask], spectrum_db_raw)

                    # --- 更新滤波后频谱图 ---
                    if self.filtered_eeg is not None and self.filtered_eeg.shape[1] >= int(1.0 * self.fs):
                        signal_data_filtered = self.filtered_eeg[0, -int(1.0 * self.fs):]
                        signal_data_filtered = signal_data_filtered - np.mean(signal_data_filtered)
                        fft_result_filtered = np.fft.fft(signal_data_filtered * window)

                        spectrum_filtered = np.abs(fft_result_filtered[positive_mask])
                        spectrum_db_filtered = 20 * np.log10(spectrum_filtered / np.max(spectrum_filtered))
                        self.freq_line_filtered.set_data(freq_bins[positive_mask], spectrum_db_filtered)

                        # --- 更新频谱对比图 ---
                        self.freq_line_compare_raw.set_data(freq_bins[positive_mask], spectrum_db_raw)
                        self.freq_line_compare_filtered.set_data(freq_bins[positive_mask], spectrum_db_filtered)

                        # --- 更新波形对比图 ---
                        wave_display_len = int(min(0.5 * self.fs, self.eeg_buffer.shape[1]))
                        wave_time_axis = np.linspace(0, 0.5, wave_display_len)
                        self.wave_line_raw.set_data(wave_time_axis, self.eeg_buffer[0, -wave_display_len:])
                        if self.filtered_eeg.shape[1] >= wave_display_len:
                            self.wave_line_filtered.set_data(wave_time_axis, self.filtered_eeg[0, -wave_display_len:])

                # 执行解码
                decision, confidences = self._decode()

                # 更新置信度条形图
                if confidences is not None:
                    for bar, conf in zip(self.conf_bars, confidences):
                        bar.set_height(conf)

                # 更新决策
                if decision is not None:
                    self.current_decision = decision
                    self.decision_text.set_text(f'🎯 {decision} Hz\n置信度: {confidences[np.argmax(confidences)]:.2f}')
                    self.decision_text.set_color('green')

                    # 添加到历史
                    self.decision_history.append(decision)
                    if len(self.decision_history) > 50:
                        self.decision_history = self.decision_history[-50:]
                else:
                    if self.current_decision is not None:
                        self.decision_text.set_text(f'⌛ 分析中...\n上次: {self.current_decision} Hz')
                    else:
                        self.decision_text.set_text('⏳ 等待数据...')
                    self.decision_text.set_color('gray')

                # 更新历史图
                if len(self.decision_history) > 0:
                    history_x = np.arange(len(self.decision_history)) * (1.0/self.refresh_rate)
                    # 限制显示最近10秒
                    display_len_hist = min(len(history_x), int(10 * self.refresh_rate))
                    self.history_line.set_data(history_x[-display_len_hist:],
                                             self.decision_history[-display_len_hist:])
                    self.ax_history.set_xlim(max(0, len(history_x) * (1.0/self.refresh_rate) - 10),
                                           len(history_x) * (1.0/self.refresh_rate))

                # 更新信号质量
                if hasattr(self, 'last_quality'):
                    for bar, val in zip(self.quality_bars, self.last_quality):
                        bar.set_height(val)
                        # 根据值设置颜色
                        if val > 0.8:
                            bar.set_color('green')
                        elif val > 0.5:
                            bar.set_color('yellow')
                        else:
                            bar.set_color('red')

        except Exception as e:
            print(f"⚠️ 异常: {e}")

        # 返回所有需要更新的元素
        return ([self.time_line_raw, self.time_line_filtered,
                 self.freq_line_raw, self.freq_line_filtered,
                 self.freq_line_compare_raw, self.freq_line_compare_filtered,
                 self.wave_line_raw, self.wave_line_filtered,
                 self.decision_text, self.history_line] +
                list(self.conf_bars) + list(self.quality_bars) + list(self.filter_responses))

    def run(self):
        """运行分析器"""
        self.connect_lsl()

        self.ani = FuncAnimation(self.fig, self.update_plot,
                                interval=int(1000/self.refresh_rate),
                                blit=True)

        print("\n🎯 实时解码分析器已启动")
        print("📈 显示: 时域波形 | 频谱 | 置信度 | 检测历史 | 当前决策 | 信号质量")
        print("⌨️ 按 Ctrl+C 退出")
        plt.show()

if __name__ == '__main__':
    decoder = EEGRealTimeDecoder(fs=250, buffer_duration=4.0, refresh_rate=20)

    try:
        decoder.run()
    except KeyboardInterrupt:
        print("\n👋 感谢使用！")
