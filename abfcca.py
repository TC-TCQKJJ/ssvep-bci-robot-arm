import numpy as np
import scipy.signal as signal


class ABFCCA:
    """
    标准滤波器组典型相关分析算法（FBCCA）。

    这里仍然保留 ABFCCA 这个类名，是为了让原来的主控程序可以继续
    `from abfcca import ABFCCA`，不用跟着大改项目结构。

    输入数据格式：
        eeg_trial: 通道数 x 采样点数

    输出数据格式：
        (target_freq, time_used, forced)

    其中 forced 在这版标准 FBCCA 中始终为 False。保留这个返回值只是为了
    兼容之前的 ABFCCA 版本，因为旧版本里有“频谱回退/强制选择”的逻辑。
    """

    def __init__(self, target_freqs, fs=250, num_harmonics=2, num_bands=5):
        # 先把目标频率排序，保证“分数下标 -> 频率”的对应关系始终稳定。
        self.target_freqs = np.asarray(sorted(target_freqs), dtype=float)
        self.fs = int(fs)

        # 真实 EEG 验证中发现，谐波数太多时会把结果吸到错误频率，
        # 比如之前很容易被 16.6 Hz 吸走。这里默认只用 2 个谐波，
        # 在保留主要 SSVEP 信息的同时减少误吸附。
        self.num_harmonics = int(num_harmonics)

        # 5 个滤波器组是当前这套真实数据上比较稳的折中：
        # 滤波器组太少，FBCCA 的优势不明显；太多，高频噪声容易参与投票。
        self.num_bands = int(num_bands)
        self.num_freqs = len(self.target_freqs)

        # FBCCA 通常给低编号滤波器组更高权重，因为 SSVEP 的主要能量
        # 往往集中在基频和低阶谐波附近。
        band_indices = np.arange(1, self.num_bands + 1, dtype=float)
        self.weights = band_indices ** (-1.25) + 0.25
        self.filter_banks = self._build_filter_banks()

    def _build_filter_banks(self):
        nyquist = self.fs / 2.0

        # 高截止频率必须低于奈奎斯特频率，否则滤波器无效。
        # 在 fs=250 Hz 时，这里实际使用的高截止频率是 90 Hz。
        high_cut = min(90.0, nyquist - 2.0)

        # FBCCA 会用多个不同低截止频率的带通滤波器去观察同一段 EEG。
        # 第一个子带保留较完整的 SSVEP 成分，后续子带逐步削弱低频，
        # 用来强调谐波信息。
        low_cuts = [6.0 + 8.0 * i for i in range(self.num_bands)]

        filter_banks = []
        for low_cut in low_cuts:
            if low_cut >= high_cut - 2.0:
                break

            # 使用二阶节形式（SOS）提升数值稳定性。
            # Chebyshev-I 滤波器过渡带较陡，FBCCA 中比较常见，
            # 适合短窗 EEG 的子带分解。
            sos = signal.cheby1(
                N=4,
                rp=1,
                Wn=[low_cut / nyquist, high_cut / nyquist],
                btype="bandpass",
                output="sos",
            )
            filter_banks.append(sos)

        if not filter_banks:
            raise ValueError("No valid FBCCA filter bank could be created.")

        self.num_bands = len(filter_banks)
        self.weights = self.weights[: self.num_bands]
        return filter_banks

    def _preprocess(self, eeg_data):
        eeg_data = np.asarray(eeg_data, dtype=np.float64)

        # 去掉每个通道的直流偏置。真实 EEG 里经常有慢漂移或放大器偏置，
        # CCA 应该比较波形形状，而不是比较通道基线。
        eeg_data = signal.detrend(eeg_data, axis=1, type="constant")

        # 对每个通道做标准化，避免某个幅值特别大的通道支配 CCA。
        # 这对电极接触质量不完全一致的真实采集尤其重要。
        std = np.std(eeg_data, axis=1, keepdims=True)
        return eeg_data / np.maximum(std, 1e-9)

    def _reference_signals(self, freq, num_samples):
        t = np.arange(num_samples, dtype=np.float64) / self.fs
        refs = []
        for harmonic in range(1, self.num_harmonics + 1):
            harmonic_freq = freq * harmonic

            # 超过奈奎斯特频率的参考信号无法被当前采样率表示，
            # 因此直接跳过，避免生成无效参考通道。
            if harmonic_freq >= self.fs / 2.0:
                continue

            # 对每个候选频率生成 sin/cos 参考信号。
            # cos 项用于吸收未知相位延迟，因为真实视觉诱发响应不会
            # 和屏幕闪烁严格同相。
            refs.append(np.sin(2.0 * np.pi * harmonic_freq * t))
            refs.append(np.cos(2.0 * np.pi * harmonic_freq * t))
        return np.asarray(refs, dtype=np.float64)

    def _cca_corr(self, x, y):
        # x: 滤波后的 EEG，形状为 通道数 x 采样点数
        # y: sin/cos 参考信号，形状为 参考通道数 x 采样点数
        #
        # CCA 的目标是寻找：
        # EEG 多通道的某个线性组合，与参考信号的某个线性组合，
        # 二者之间最大的相关性。
        x = signal.detrend(x, axis=1, type="constant")
        y = signal.detrend(y, axis=1, type="constant")

        # QR/SVD 前先标准化，避免相关性被通道幅值大小影响。
        x_std = np.std(x, axis=1, keepdims=True)
        y_std = np.std(y, axis=1, keepdims=True)
        x = x / np.maximum(x_std, 1e-9)
        y = y / np.maximum(y_std, 1e-9)

        try:
            # QR 分解用于把时间序列正交化。
            # Qx.T @ Qy 的奇异值就是典型相关系数，
            # 其中最大的奇异值作为该频率在该滤波子带下的 CCA 分数。
            qx, _ = np.linalg.qr(x.T, mode="reduced")
            qy, _ = np.linalg.qr(y.T, mode="reduced")
            if qx.size == 0 or qy.size == 0:
                return 0.0
            corr = np.linalg.svd(qx.T @ qy, compute_uv=False)[0]
        except np.linalg.LinAlgError:
            return 0.0

        if not np.isfinite(corr):
            return 0.0
        return float(np.clip(corr, 0.0, 1.0))

    def _fbcca_scores(self, eeg_data):
        eeg_data = self._preprocess(eeg_data)
        num_samples = eeg_data.shape[1]

        # 每个窗口内，按窗口长度为所有候选频率预先生成参考信号。
        references = [
            self._reference_signals(freq, num_samples) for freq in self.target_freqs
        ]

        scores = np.zeros(self.num_freqs, dtype=np.float64)
        min_padlen = 15

        for band_idx, sos in enumerate(self.filter_banks):
            # 优先使用零相位滤波，避免滤波器引入额外相位延迟。
            # 如果窗口太短导致 filtfilt 失败，则退回普通滤波。
            if num_samples > min_padlen:
                try:
                    filtered = signal.sosfiltfilt(sos, eeg_data, axis=1)
                except ValueError:
                    filtered = signal.sosfilt(sos, eeg_data, axis=1)
            else:
                filtered = eeg_data

            band_scores = np.zeros(self.num_freqs, dtype=np.float64)
            for freq_idx, ref in enumerate(references):
                if ref.shape[0] < 2:
                    continue
                rho = self._cca_corr(filtered, ref)

                # FBCCA 对 CCA 相关系数取平方后再做加权融合。
                # 平方后所有相关性都为正，同时更强调清晰匹配的频率。
                band_scores[freq_idx] = rho * rho

            # 这里就是 filter-bank 的核心：多个子带的分数按权重相加。
            scores += self.weights[band_idx] * band_scores

        return scores

    def _decision_from_scores(self, scores):
        if self.num_freqs == 0:
            return None, 0.0, 0.0

        order = np.argsort(scores)[::-1]
        best_idx = int(order[0])
        best_score = float(scores[best_idx])
        second_score = float(scores[order[1]]) if len(order) > 1 else 0.0
        margin = best_score - second_score
        ratio = best_score / max(second_score, 1e-9)

        # CCA 在纯噪声里也一定会有“最大分数”的频率。
        # 机械臂控制不能强行猜，因此分数太低或第一第二名太接近时，
        # 返回 None，让主控等待下一次更稳定的识别结果。
        if best_score < 0.08:
            return None, best_score, margin
        if len(order) > 1 and margin < 0.015 and ratio < 1.12:
            return None, best_score, margin

        return float(self.target_freqs[best_idx]), best_score, margin

    def decode(
        self,
        eeg_trial,
        t_min=0.8,
        t_max=4.0,
        t_step=0.1,
        alpha=0.01,
        latency=0.14,
    ):
        # 保留旧版 ABFCCA 的函数签名，方便主控代码无缝调用。
        # t_step 和 alpha 是旧版自适应早停逻辑用的参数；
        # 标准 FBCCA 不使用它们，而是基于当前可用窗口做一次判决。
        if eeg_trial is None or eeg_trial.ndim != 2:
            return None, None, False

        # 跳过刺激刚开始的一小段时间，用于补偿视觉延迟和视线刚切换时
        # 产生的不稳定 EEG。
        start_sample = int(max(0.0, latency) * self.fs)
        min_samples = start_sample + int(max(0.6, t_min) * self.fs)
        if eeg_trial.shape[1] < min_samples:
            return None, None, False

        # 在线运行时，主控会随着 EEG 缓冲区增长反复调用 decode。
        # 这里使用当前已经到达的数据，但最多不超过 t_max。
        available_t = (eeg_trial.shape[1] - start_sample) / self.fs
        decision_t = min(max(t_min, available_t), t_max)
        end_sample = start_sample + int(decision_t * self.fs)
        end_sample = min(end_sample, eeg_trial.shape[1])

        if end_sample - start_sample < int(max(0.6, t_min) * self.fs):
            return None, None, False

        window = eeg_trial[:, start_sample:end_sample]
        scores = self._fbcca_scores(window)
        target_freq, _, _ = self._decision_from_scores(scores)
        if target_freq is None:
            return None, None, False

        # 返回实际参与判决的 EEG 时长。forced 固定为 False，
        # 表示这版没有使用额外的频谱回退强制判决。
        return target_freq, (end_sample - start_sample) / self.fs, False
