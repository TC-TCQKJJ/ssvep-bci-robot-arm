import csv
import json
import os
import time
from collections import Counter, deque

import numpy as np
import requests
from pylsl import StreamInlet, resolve_byprop

from abfcca import ABFCCA

try:
    import msvcrt

    HAS_MSVCRT = True
except ImportError:
    HAS_MSVCRT = False


DEBUG_MODE = True
DEBUG_SAMPLES = 100


class BCIController:
    def __init__(self):
        self.ESP8266_URL = os.getenv(
            "ESP8266_URL", "http://192.168.1.1/cmd"
        ).rstrip("/")
        self.DRY_RUN = os.getenv("BCI_DRY_RUN", "0").lower() in {
            "1",
            "true",
            "yes",
        }
        self.FILE_PATH = os.getenv("BCI_STATE_FILE", "step_values.json")
        self.last_file_time = 0
        self.preprocess_debug_printed = False
        self.MODE_SWITCH_FREQ = 20.5
        self.ADAPT_PROBE_FREQS = (9.7, 11.8, 13.0, 15.8)

        self.state = {
            "mode": "joint",
            "joint_steps": [50] * 6,
            "linear_steps": [50] * 4,
            "last_detected_freq": None,
            "last_detected_time": 0.0,
            "frequency_profile": "balanced",
            "adaptation_completed": False,
            "adaptation_detected_freq": None,
            "adaptation_detected_time": 0.0,
        }
        self.gripper_closed = False
        self.decoder_cache = {}
        self.profile_command_maps = self._build_profile_command_maps()

    def _build_profile_command_maps(self):
        return {
            "balanced": {
                "joint": {
                    8.8: {"action": "JOINT", "axis": "1", "dir": "+", "step_idx": 0},
                    8.0: {"action": "JOINT", "axis": "1", "dir": "-", "step_idx": 0},
                    10.7: {"action": "JOINT", "axis": "2", "dir": "+", "step_idx": 1},
                    11.8: {"action": "JOINT", "axis": "2", "dir": "-", "step_idx": 1},
                    13.0: {"action": "JOINT", "axis": "3", "dir": "+", "step_idx": 2},
                    14.3: {"action": "JOINT", "axis": "3", "dir": "-", "step_idx": 2},
                    15.8: {"action": "JOINT", "axis": "4", "dir": "+", "step_idx": 3},
                    9.7: {"action": "JOINT", "axis": "4", "dir": "-", "step_idx": 3},
                    17.4: {"action": "JOINT", "axis": "5", "dir": "+", "step_idx": 4},
                    19.2: {"action": "JOINT", "axis": "5", "dir": "-", "step_idx": 4},
                    16.6: {"action": "GRIPPER"},
                },
                "linear": {
                    10.7: {"action": "LINEAR", "axis": "X", "dir": "+", "step_idx": 0},
                    8.8: {"action": "LINEAR", "axis": "X", "dir": "-", "step_idx": 0},
                    11.8: {"action": "LINEAR", "axis": "Y", "dir": "+", "step_idx": 1},
                    13.0: {"action": "LINEAR", "axis": "Y", "dir": "-", "step_idx": 1},
                    9.7: {"action": "LINEAR", "axis": "Z", "dir": "+", "step_idx": 2},
                    15.8: {"action": "LINEAR", "axis": "Z", "dir": "-", "step_idx": 2},
                    14.3: {"action": "GRIPPER"},
                },
            },
            "low_band": {
                "joint": {
                    8.0: {"action": "JOINT", "axis": "1", "dir": "+", "step_idx": 0},
                    8.8: {"action": "JOINT", "axis": "1", "dir": "-", "step_idx": 0},
                    9.7: {"action": "JOINT", "axis": "2", "dir": "+", "step_idx": 1},
                    10.7: {"action": "JOINT", "axis": "2", "dir": "-", "step_idx": 1},
                    11.8: {"action": "JOINT", "axis": "3", "dir": "+", "step_idx": 2},
                    13.0: {"action": "JOINT", "axis": "3", "dir": "-", "step_idx": 2},
                    14.3: {"action": "JOINT", "axis": "4", "dir": "+", "step_idx": 3},
                    15.8: {"action": "JOINT", "axis": "4", "dir": "-", "step_idx": 3},
                    17.4: {"action": "JOINT", "axis": "5", "dir": "+", "step_idx": 4},
                    19.2: {"action": "JOINT", "axis": "5", "dir": "-", "step_idx": 4},
                    16.6: {"action": "GRIPPER"},
                },
                "linear": {
                    9.7: {"action": "LINEAR", "axis": "X", "dir": "+", "step_idx": 0},
                    8.8: {"action": "LINEAR", "axis": "X", "dir": "-", "step_idx": 0},
                    10.7: {"action": "LINEAR", "axis": "Y", "dir": "+", "step_idx": 1},
                    11.8: {"action": "LINEAR", "axis": "Y", "dir": "-", "step_idx": 1},
                    13.0: {"action": "LINEAR", "axis": "Z", "dir": "+", "step_idx": 2},
                    15.8: {"action": "LINEAR", "axis": "Z", "dir": "-", "step_idx": 2},
                    14.3: {"action": "GRIPPER"},
                },
            },
            "high_band": {
                "joint": {
                    8.0: {"action": "JOINT", "axis": "1", "dir": "+", "step_idx": 0},
                    8.8: {"action": "JOINT", "axis": "1", "dir": "-", "step_idx": 0},
                    11.8: {"action": "JOINT", "axis": "2", "dir": "+", "step_idx": 1},
                    14.3: {"action": "JOINT", "axis": "2", "dir": "-", "step_idx": 1},
                    13.0: {"action": "JOINT", "axis": "3", "dir": "+", "step_idx": 2},
                    15.8: {"action": "JOINT", "axis": "3", "dir": "-", "step_idx": 2},
                    17.4: {"action": "JOINT", "axis": "4", "dir": "+", "step_idx": 3},
                    19.2: {"action": "JOINT", "axis": "4", "dir": "-", "step_idx": 3},
                    9.7: {"action": "JOINT", "axis": "5", "dir": "+", "step_idx": 4},
                    10.7: {"action": "JOINT", "axis": "5", "dir": "-", "step_idx": 4},
                    16.6: {"action": "GRIPPER"},
                },
                "linear": {
                    10.7: {"action": "LINEAR", "axis": "X", "dir": "+", "step_idx": 0},
                    8.8: {"action": "LINEAR", "axis": "X", "dir": "-", "step_idx": 0},
                    13.0: {"action": "LINEAR", "axis": "Y", "dir": "+", "step_idx": 1},
                    14.3: {"action": "LINEAR", "axis": "Y", "dir": "-", "step_idx": 1},
                    11.8: {"action": "LINEAR", "axis": "Z", "dir": "+", "step_idx": 2},
                    16.6: {"action": "LINEAR", "axis": "Z", "dir": "-", "step_idx": 2},
                    15.8: {"action": "GRIPPER"},
                },
            },
        }

    def _get_profile_name(self):
        profile = self.state.get("frequency_profile", "balanced")
        if profile not in self.profile_command_maps:
            return "balanced"
        return profile

    def _get_mode_command_map(self, mode=None):
        profile_name = self._get_profile_name()
        target_mode = mode or self.state.get("mode", "joint")
        return self.profile_command_maps[profile_name][target_mode]

    def _get_active_target_freqs(self):
        profile_name = self._get_profile_name()
        target_freqs = {self.MODE_SWITCH_FREQ}
        target_freqs.update(self.profile_command_maps[profile_name]["joint"].keys())
        target_freqs.update(self.profile_command_maps[profile_name]["linear"].keys())
        return sorted(target_freqs)

    def _get_all_target_freqs(self):
        target_freqs = {self.MODE_SWITCH_FREQ}
        target_freqs.update(self.ADAPT_PROBE_FREQS)
        for profile_maps in self.profile_command_maps.values():
            target_freqs.update(profile_maps["joint"].keys())
            target_freqs.update(profile_maps["linear"].keys())
        return sorted(target_freqs)

    def _get_decoder(self, target_freqs, fs):
        key = (tuple(sorted(target_freqs)), fs)
        if key not in self.decoder_cache:
            self.decoder_cache[key] = ABFCCA(
                target_freqs=sorted(target_freqs),
                fs=fs,
                num_bands=5,
                num_harmonics=2,
            )
        return self.decoder_cache[key]

    def _select_eeg_stream(self, eeg_streams):
        scored_streams = []
        for stream in eeg_streams:
            name = (stream.name() or "").lower()
            source_id = (stream.source_id() or "").lower()
            score = 0
            if "mock" in name or "mock" in source_id:
                score -= 10
            if "amplifier" in name or "amplifier" in source_id:
                score += 10
            if name == "eeg":
                score += 3
            scored_streams.append((score, stream))

        scored_streams.sort(key=lambda item: item[0], reverse=True)
        selected = scored_streams[0][1]

        print("检测到以下 EEG 流:")
        for score, stream in scored_streams:
            print(
                f"  name={stream.name()} source_id={stream.source_id()} "
                f"srate={stream.nominal_srate()} score={score}"
            )
        print(f"当前选择: {selected.name()} ({selected.source_id()})")
        return selected

    def _normalize_eeg_units(self, eeg_matrix):
        median_abs = np.median(np.abs(eeg_matrix))
        scale_factor = 1.0
        if median_abs > 1000:
            scale_factor = 0.001
            eeg_matrix = eeg_matrix * scale_factor
        return eeg_matrix, scale_factor

    def _preprocess_eeg(self, eeg_matrix):
        eeg_matrix = np.asarray(eeg_matrix, dtype=np.float64)
        eeg_matrix, scale_factor = self._normalize_eeg_units(eeg_matrix)
        raw_channel_offset = np.mean(eeg_matrix, axis=1)
        eeg_matrix = eeg_matrix - raw_channel_offset[:, None]

        channel_weights = np.array(
            [1.0, 1.0, 1.0, 0.7, 0.5, 0.5, 1.0, 1.0], dtype=np.float64
        )
        eeg_matrix = eeg_matrix * channel_weights.reshape(-1, 1)

        preprocess_info = {
            "scale_factor": scale_factor,
            "raw_offset_uv": raw_channel_offset,
            "signal_std_uv": float(np.std(eeg_matrix)),
            "peak_to_peak_uv": float(np.max(np.ptp(eeg_matrix, axis=1))),
        }
        return eeg_matrix, preprocess_info

    def _filter_chunk_by_marker(self, chunk, timestamps, marker_ts):
        if marker_ts is None or not timestamps:
            return chunk
        return [sample for sample, ts in zip(chunk, timestamps) if ts >= marker_ts]

    def _is_stable_decision(self, recent_results, min_count=3):
        if len(recent_results) < min_count:
            return None
        freq, count = Counter(recent_results).most_common(1)[0]
        if count >= min_count and recent_results[-1] == freq:
            return freq
        return None

    def sync_state_from_file(self):
        if not os.path.exists(self.FILE_PATH):
            return
        try:
            current_mtime = os.path.getmtime(self.FILE_PATH)
            if current_mtime > self.last_file_time:
                with open(self.FILE_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    self.state.update(data)
                self.last_file_time = current_mtime
        except Exception:
            pass

    def save_state_to_file(self):
        try:
            with open(self.FILE_PATH, "w", encoding="utf-8") as f:
                json.dump(self.state, f, indent=4)
            self.last_file_time = os.path.getmtime(self.FILE_PATH)
        except Exception:
            pass

    def adjust_step_value(self, delta):
        for i in range(6):
            self.state["joint_steps"][i] = max(
                0, min(100, self.state["joint_steps"][i] + delta)
            )
        for i in range(4):
            self.state["linear_steps"][i] = max(
                0, min(100, self.state["linear_steps"][i] + delta)
            )
        self.save_state_to_file()
        print(
            f"步进值已调整({delta})，当前: 关节={self.state['joint_steps'][0]}, "
            f"直线={self.state['linear_steps'][0]}"
        )

    def execute_command(self, freq, allow_output=True, adaptation=False):
        self.sync_state_from_file()
        now = time.time()

        if adaptation:
            self.state["adaptation_detected_freq"] = freq
            self.state["adaptation_detected_time"] = now
            self.save_state_to_file()
            print(f"快速适配检测到: {freq}Hz")
            return

        self.state["last_detected_freq"] = freq
        self.state["last_detected_time"] = now
        self.save_state_to_file()

        if not allow_output:
            return

        if abs(freq - self.MODE_SWITCH_FREQ) <= 1e-6:
            new_mode = "linear" if self.state["mode"] == "joint" else "joint"
            self.state["mode"] = new_mode
            self.save_state_to_file()
            print(f"\n模式切换触发，当前模式: {new_mode}")
            return

        mode = self.state["mode"]
        cmd_info = self._get_mode_command_map(mode).get(freq)
        if not cmd_info:
            return

        action = cmd_info["action"]
        if action == "GRIPPER":
            self.gripper_closed = not self.gripper_closed
            angle = 100 if self.gripper_closed else 0
            cmd_str = f"GRIPPER{angle}"
        else:
            axis = cmd_info["axis"]
            direction = cmd_info["dir"]
            step_list = (
                self.state["joint_steps"]
                if mode == "joint"
                else self.state["linear_steps"]
            )
            step_val = step_list[cmd_info["step_idx"]]
            cmd_str = f"{action}{axis}{direction}{step_val}"

        print(f"\n触发控制: {freq}Hz => [{cmd_str}]")
        if self.DRY_RUN:
            print("演示模式：已跳过机械臂指令发送")
            return
        try:
            cmd_encoded = cmd_str.replace("+", "_")
            res = requests.get(f"{self.ESP8266_URL}?cmd={cmd_encoded}", timeout=1.0)
            if res.status_code == 200:
                print("机械臂指令发送成功")
        except requests.exceptions.RequestException as exc:
            print(f"机械臂通信失败: {exc}")

    def _check_spectrum_quality(self, eeg_matrix, fs, target_freqs):
        avg_signal = np.mean(eeg_matrix, axis=0)
        avg_signal = avg_signal - np.mean(avg_signal)

        n_samples = len(avg_signal)
        fft_result = np.fft.fft(avg_signal)
        freqs = np.fft.fftfreq(n_samples, 1 / fs)
        positive_mask = freqs >= 0
        freqs_pos = freqs[positive_mask]
        spectrum = np.abs(fft_result[positive_mask])

        for target_freq in target_freqs:
            for harmonic in (1, 2, 3):
                harmonic_freq = target_freq * harmonic
                if harmonic_freq >= fs / 2:
                    continue
                idx = np.argmin(np.abs(freqs_pos - harmonic_freq))
                local_mask = (freqs_pos >= harmonic_freq - 0.8) & (
                    freqs_pos <= harmonic_freq + 0.8
                )
                local_floor = (
                    np.median(spectrum[local_mask])
                    if np.any(local_mask)
                    else np.median(spectrum)
                )
                if spectrum[idx] / max(local_floor, 1e-9) > 1.15:
                    return True
        return False

    def _parse_marker_context(self, marker_name):
        if marker_name == "Trial_Start":
            self.sync_state_from_file()
            return {
                "start_decoding": True,
                "adaptation": False,
                "allow_output": True,
                "decode_window": 4.0,
                "target_freqs": self._get_active_target_freqs(),
            }

        prefix = "Adapt_Probe_Start_"
        if marker_name.startswith(prefix):
            return {
                "start_decoding": True,
                "adaptation": True,
                "allow_output": False,
                "decode_window": 3.0,
                "target_freqs": list(self.ADAPT_PROBE_FREQS),
            }

        return {"start_decoding": False}

    def _try_connect_marker_stream(self):
        marker_streams = resolve_byprop("type", "Markers", timeout=1)
        if not marker_streams:
            return None
        print("已连接 Marker 流")
        return StreamInlet(marker_streams[0])

    def run(self):
        try:
            print("正在寻找 EEG 数据流...")
            eeg_streams = resolve_byprop("type", "EEG", timeout=10)
            if not eeg_streams:
                print("没找到 EEG 数据流，请先启动发送端")
                return

            selected_stream = self._select_eeg_stream(eeg_streams)
            eeg_inlet = StreamInlet(selected_stream)
            eeg_fs = int(eeg_inlet.info().nominal_srate()) or 250
            print(f"已连接 EEG 流，采样率 {eeg_fs}Hz")

            print("正在寻找 Marker 流...")
            marker_inlet = self._try_connect_marker_stream()
            if marker_inlet is None:
                print("暂未找到 Marker 流，main 将保持等待直到 stimulus 启动")
        except Exception as exc:
            print(f"初始化失败: {exc}")
            return

        print("\n==================================")
        print("BCI 引擎已启动，等待刺激开始...")
        print("按 q 退出，按 + / - 调整步进")
        print("==================================")

        inlet_debug_count = 0
        inlet_debug_file = None
        inlet_debug_writer = None
        if DEBUG_MODE:
            inlet_debug_file = open("eeg_lsl_inlet_debug.csv", "w", newline="")
            inlet_debug_writer = csv.writer(inlet_debug_file)
            inlet_debug_writer.writerow(["sample_index"] + [f"ch{i+1}" for i in range(8)])

        while True:
            if HAS_MSVCRT and msvcrt.kbhit():
                key = msvcrt.getch().decode("utf-8")
                if key == "q":
                    break
                if key == "+":
                    self.adjust_step_value(5)
                elif key == "-":
                    self.adjust_step_value(-5)

            try:
                sample, _ = eeg_inlet.pull_sample(timeout=0.01)
                if DEBUG_MODE and inlet_debug_count < DEBUG_SAMPLES and sample:
                    print(
                        f"{inlet_debug_count:^10} "
                        + " ".join([f"{ch:^8.2f}" for ch in sample])
                    )
                    inlet_debug_writer.writerow([inlet_debug_count] + list(sample))
                    inlet_debug_count += 1
            except Exception as exc:
                print(f"EEG 流断开，退出程序: {exc}")
                break

            start_decoding = False
            marker_ts = None
            adaptation = False
            allow_output = True
            decode_window = 4.0
            target_freqs = self._get_active_target_freqs()

            if marker_inlet is None:
                marker_inlet = self._try_connect_marker_stream()
                if marker_inlet is None:
                    time.sleep(0.1)
                    continue

            if marker_inlet:
                marker, marker_ts = marker_inlet.pull_sample(timeout=0.1)
                if marker:
                    context = self._parse_marker_context(marker[0])
                    start_decoding = context.get("start_decoding", False)
                    adaptation = context.get("adaptation", False)
                    allow_output = context.get("allow_output", True)
                    decode_window = context.get("decode_window", 4.0)
                    target_freqs = context.get("target_freqs", target_freqs)
                    if start_decoding:
                        if adaptation:
                            print(f"\n[快速适配] 收到探测 Marker: {marker[0]}")
                        else:
                            print("\n[脑电中枢] 收到刺激开始 Marker，按时间戳对齐解码窗口")

            if not start_decoding:
                continue

            decoder = self._get_decoder(target_freqs, eeg_fs)
            eeg_buffer = []
            start_time = time.time()
            decoded_flag = False
            recent_results = deque(maxlen=4 if adaptation else 5)

            while time.time() - start_time < decode_window:
                chunk, chunk_timestamps = eeg_inlet.pull_chunk(timeout=0.0)
                if chunk:
                    eeg_buffer.extend(
                        self._filter_chunk_by_marker(chunk, chunk_timestamps, marker_ts)
                    )

                if len(eeg_buffer) <= int(0.8 * eeg_fs):
                    time.sleep(0.02)
                    continue

                eeg_matrix = np.array(eeg_buffer).T
                eeg_matrix, preprocess_info = self._preprocess_eeg(eeg_matrix)

                if DEBUG_MODE and not self.preprocess_debug_printed:
                    offsets = ", ".join(
                        f"{val:.2f}" for val in preprocess_info["raw_offset_uv"]
                    )
                    print("\n=== EEG 预处理统计 ===")
                    print(f"单位缩放系数: {preprocess_info['scale_factor']}")
                    print(f"各通道原始均值(uV): {offsets}")
                    print(
                        "预处理后整体标准差(uV): "
                        f"{preprocess_info['signal_std_uv']:.4f}"
                    )
                    print(
                        "预处理后最大峰峰值(uV): "
                        f"{preprocess_info['peak_to_peak_uv']:.4f}"
                    )
                    self.preprocess_debug_printed = True

                max_val = np.max(np.abs(eeg_matrix))
                if max_val > 200:
                    time.sleep(0.05)
                    continue

                signal_std = np.std(eeg_matrix)
                if signal_std < 0.05 or signal_std > 120:
                    time.sleep(0.05)
                    continue

                signal_energy = np.sum(eeg_matrix ** 2) / eeg_matrix.size
                if signal_energy < 0.001:
                    time.sleep(0.05)
                    continue

                if not self._check_spectrum_quality(eeg_matrix, eeg_fs, target_freqs):
                    time.sleep(0.05)
                    continue

                target_freq, time_used, forced = decoder.decode(
                    eeg_trial=eeg_matrix,
                    t_min=1.0 if adaptation else 3.5,
                    t_max=decode_window,
                    t_step=0.1,
                    alpha=0.01,
                )

                if target_freq is None:
                    time.sleep(0.02)
                    continue

                recent_results.append(target_freq)
                stable_freq = self._is_stable_decision(
                    list(recent_results),
                    min_count=2 if adaptation else 3,
                )
                if stable_freq is None:
                    time.sleep(0.02)
                    continue

                if adaptation:
                    print(
                        f"快速适配锁定成功，耗时 {time_used:.2f}s => "
                        f"{stable_freq}Hz{' (频谱回退)' if forced else ''}"
                    )
                else:
                    print(
                        f"脑电锁定! 耗时 {time_used:.2f}s => "
                        f"确认频率: {stable_freq}Hz{' (频谱回退)' if forced else ''}"
                    )
                self.execute_command(
                    stable_freq,
                    allow_output=allow_output,
                    adaptation=adaptation,
                )
                decoded_flag = True
                break

            if not decoded_flag:
                if adaptation:
                    print("快速适配本轮未得到稳定识别")
                else:
                    print(f"超过 {decode_window:.1f} 秒仍未稳定识别，本次控制取消")

        if DEBUG_MODE and inlet_debug_file:
            inlet_debug_file.close()
            print(f"\n调试数据已保存到 eeg_lsl_inlet_debug.csv，共 {inlet_debug_count} 行")


if __name__ == "__main__":
    bci = BCIController()
    bci.run()
