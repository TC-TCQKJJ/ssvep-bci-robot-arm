import json
import math
import os
import time

from psychopy import core, event, visual
from pylsl import StreamInfo, StreamOutlet, local_clock


class SSVEPStimulator:
    def __init__(self):
        self.TRIAL_DURATION = 4.0
        self.REST_DURATION = 3.0
        self.MODE_FREQ = 20.5
        self.FILE_PATH = "step_values.json"
        self.last_file_time = 0

        self.feedback_duration = 1.5
        self.ADAPTIVE_TRIAL_END = True
        self.SUCCESS_HOLD_DURATION = 0.8

        self.ENABLE_MICRO_ADAPTATION = True
        self.ADAPT_REST_DURATION = 0.6
        self.ADAPT_TRIAL_DURATION = 3.0
        self.ADAPT_SUCCESS_HOLD = 0.5
        self.ADAPT_PROBE_FREQS = [9.7, 11.8, 13.0, 15.8]
        self.ADAPT_PROFILE_MAP = {
            9.7: "low_band",
            11.8: "balanced",
            13.0: "balanced",
            15.8: "high_band",
        }

        self.state = {
            "mode": "joint",
            "joint_steps": [50] * 6,
            "linear_steps": [50] * 4,
            "fullscreen": False,
            "last_detected_freq": None,
            "last_detected_time": 0.0,
            "frequency_profile": "balanced",
            "adaptation_completed": False,
            "adaptation_detected_freq": None,
            "adaptation_detected_time": 0.0,
        }

        # Near-isoluminant palette to reduce brightness-driven attention capture.
        self.colors = [
            "#6FA8DC",
            "#7FB7BE",
            "#8FA7D8",
            "#7FA8A4",
            "#88A8C8",
            "#7FA7C6",
        ]

        self.base_positions = {
            "joint": {
                "舵机1+": {"pos": (-0.82, 0.54), "color_idx": 0, "size": (0.15, 0.24)},
                "舵机2+": {"pos": (-0.27, 0.54), "color_idx": 1, "size": (0.15, 0.24)},
                "舵机3+": {"pos": (0.27, 0.54), "color_idx": 2, "size": (0.15, 0.24)},
                "舵机4+": {"pos": (0.82, 0.54), "color_idx": 3, "size": (0.15, 0.24)},
                "舵机1-": {"pos": (-0.82, 0.04), "color_idx": 0, "size": (0.15, 0.24)},
                "舵机2-": {"pos": (-0.27, 0.04), "color_idx": 1, "size": (0.15, 0.24)},
                "舵机3-": {"pos": (0.27, 0.04), "color_idx": 2, "size": (0.15, 0.24)},
                "舵机4-": {"pos": (0.82, 0.04), "color_idx": 3, "size": (0.15, 0.24)},
                "舵机5+": {"pos": (-0.48, -0.54), "color_idx": 4, "size": (0.15, 0.24)},
                "舵机5-": {"pos": (0.0, -0.54), "color_idx": 4, "size": (0.15, 0.24)},
                "夹爪开合": {"pos": (0.48, -0.54), "color_idx": 5, "size": (0.21, 0.24)},
            },
            "linear": {
                "Y+ (前)": {"pos": (0.0, 0.68), "color_idx": 1, "size": (0.15, 0.24)},
                "Y- (后)": {"pos": (0.0, -0.62), "color_idx": 1, "size": (0.15, 0.24)},
                "X- (左)": {"pos": (-0.72, 0.03), "color_idx": 0, "size": (0.15, 0.24)},
                "X+ (右)": {"pos": (0.72, 0.03), "color_idx": 0, "size": (0.15, 0.24)},
                "Z+ (上)": {"pos": (-0.72, 0.68), "color_idx": 2, "size": (0.15, 0.24)},
                "Z- (下)": {"pos": (-0.72, -0.62), "color_idx": 2, "size": (0.15, 0.24)},
                "夹爪开合": {"pos": (0.72, -0.62), "color_idx": 3, "size": (0.21, 0.24)},
            },
        }

        self.profile_frequencies = {
            "balanced": {
                "joint": {
                    "舵机1+": 8.8,
                    "舵机2+": 10.7,
                    "舵机3+": 13.0,
                    "舵机4+": 15.8,
                    "舵机1-": 8.0,
                    "舵机2-": 11.8,
                    "舵机3-": 14.3,
                    "舵机4-": 9.7,
                    "舵机5+": 17.4,
                    "舵机5-": 19.2,
                    "夹爪开合": 16.6,
                },
                "linear": {
                    "Y+ (前)": 11.8,
                    "Y- (后)": 13.0,
                    "X- (左)": 8.8,
                    "X+ (右)": 10.7,
                    "Z+ (上)": 9.7,
                    "Z- (下)": 15.8,
                    "夹爪开合": 14.3,
                },
            },
            "low_band": {
                "joint": {
                    "舵机1+": 8.0,
                    "舵机2+": 9.7,
                    "舵机3+": 11.8,
                    "舵机4+": 14.3,
                    "舵机1-": 8.8,
                    "舵机2-": 10.7,
                    "舵机3-": 13.0,
                    "舵机4-": 15.8,
                    "舵机5+": 17.4,
                    "舵机5-": 19.2,
                    "夹爪开合": 16.6,
                },
                "linear": {
                    "Y+ (前)": 10.7,
                    "Y- (后)": 11.8,
                    "X- (左)": 8.8,
                    "X+ (右)": 9.7,
                    "Z+ (上)": 13.0,
                    "Z- (下)": 15.8,
                    "夹爪开合": 14.3,
                },
            },
            "high_band": {
                "joint": {
                    "舵机1+": 8.0,
                    "舵机2+": 11.8,
                    "舵机3+": 13.0,
                    "舵机4+": 17.4,
                    "舵机1-": 8.8,
                    "舵机2-": 14.3,
                    "舵机3-": 15.8,
                    "舵机4-": 19.2,
                    "舵机5+": 9.7,
                    "舵机5-": 10.7,
                    "夹爪开合": 16.6,
                },
                "linear": {
                    "Y+ (前)": 13.0,
                    "Y- (后)": 14.3,
                    "X- (左)": 8.8,
                    "X+ (右)": 10.7,
                    "Z+ (上)": 11.8,
                    "Z- (下)": 16.6,
                    "夹爪开合": 15.8,
                },
            },
        }

        self.active_profile = self.state["frequency_profile"]
        self.ui_config = self._build_ui_config(self.active_profile)

        self.init_lsl()
        self.init_window()

    def _build_ui_config(self, profile_name):
        layout = {}
        freq_layout = self.profile_frequencies[profile_name]
        for mode, entries in self.base_positions.items():
            layout[mode] = {}
            for name, base_cfg in entries.items():
                layout[mode][name] = {
                    "freq": freq_layout[mode][name],
                    "pos": base_cfg["pos"],
                    "color_idx": base_cfg["color_idx"],
                    "size": base_cfg["size"],
                }
        return layout

    def _apply_profile(self, profile_name):
        if profile_name not in self.profile_frequencies:
            profile_name = "balanced"
        if self.active_profile == profile_name and hasattr(self, "stim_elements"):
            return
        self.active_profile = profile_name
        self.ui_config = self._build_ui_config(profile_name)
        if hasattr(self, "win"):
            self.init_window()

    def init_lsl(self):
        info = StreamInfo("SSVEP_Markers", "Markers", 1, 0, "string", "stim_marker_001")
        self.outlet = StreamOutlet(info)

    def _push_marker(self, marker_name):
        self.outlet.push_sample([marker_name], timestamp=local_clock())

    def init_window(self):
        if hasattr(self, "win"):
            self.win.close()

        self.win = visual.Window(
            size=(1200, 800),
            fullscr=self.state["fullscreen"],
            color=[-1, -1, -1],
            units="norm",
            allowGUI=True,
        )

        self.cross = visual.TextStim(self.win, text="+", color="red", height=0.1)
        self.mode_text = visual.TextStim(
            self.win, text="", color="white", pos=(0, 0.9), height=0.05
        )
        self.step_text = visual.TextStim(
            self.win, text="", color="white", pos=(0.86, -0.9), height=0.04
        )
        self.profile_text = visual.TextStim(
            self.win, text="", color="#C7D7E7", pos=(-0.1, 0.9), height=0.04
        )
        self.hint_text = visual.TextStim(
            self.win, text="", color="#E6EEF7", pos=(0.0, -0.9), height=0.04
        )

        self.mode_rect = visual.Rect(
            self.win,
            width=0.15,
            height=0.2,
            pos=(-0.85, 0.85),
            fillColor="#FFC107",
        )
        self.mode_label = visual.TextStim(
            self.win, text="模式切换", color="white", pos=(-0.85, 0.72), height=0.03
        )

        self.adapt_rect = visual.Rect(
            self.win,
            width=0.28,
            height=0.28,
            pos=(0.0, 0.0),
            fillColor=self.colors[1],
        )
        self.adapt_border = visual.Rect(
            self.win,
            width=0.33,
            height=0.33,
            pos=(0.0, 0.0),
            lineColor="white",
            lineWidth=3,
            fillColor=None,
        )
        self.adapt_label = visual.TextStim(
            self.win,
            text="请注视中央方块",
            color="white",
            pos=(0.0, -0.24),
            height=0.05,
        )
        self.adapt_info = visual.TextStim(
            self.win,
            text="",
            color="#D8E6F4",
            pos=(0.0, 0.32),
            height=0.04,
        )

        self.stim_elements = {"joint": [], "linear": []}
        for mode in ("joint", "linear"):
            for name, cfg in self.ui_config[mode].items():
                x, y = cfg["pos"]
                w, h = cfg["size"]
                if self.state["fullscreen"]:
                    #x *= 0.72
                    #y *= 0.78
                    w *= 0.75

                rect = visual.Rect(
                    self.win,
                    width=w,
                    height=h,
                    pos=(x, y),
                    fillColor=self.colors[cfg["color_idx"]],
                )
                border = visual.Rect(
                    self.win,
                    width=w + 0.03,
                    height=h + 0.03,
                    pos=(x, y),
                    lineColor="red",
                    lineWidth=4,
                    fillColor=None,
                    opacity=0.0,
                )
                label_y = y - (h / 2) - 0.05
                label = visual.TextStim(
                    self.win, text=name, color="white", pos=(x, label_y), height=0.035
                )
                fixation = visual.TextStim(
                    self.win,
                    text="+",
                    color="white",
                    pos=(x, y),
                    height=min(w, h) * 0.38,
                    bold=True,
                )
                self.stim_elements[mode].append(
                    {
                        "rect": rect,
                        "border": border,
                        "label": label,
                        "fixation": fixation,
                        "freq": cfg["freq"],
                    }
                )

        self.update_texts()

    def update_texts(self):
        mode_str = "直线运动" if self.state["mode"] == "linear" else "关节控制"
        self.mode_text.text = f"当前模式: {mode_str}"
        self.profile_text.text = f"频率布局: {self.active_profile}"
        step_val = (
            self.state["linear_steps"][0]
            if self.state["mode"] == "linear"
            else self.state["joint_steps"][0]
        )
        self.step_text.text = f"步进值 {step_val}%"
        self.hint_text.text = "q 退出  m 切换模式  f 全屏  +/- 调步进"

    def sync_file_io(self, force_write=False):
        try:
            if force_write:
                with open(self.FILE_PATH, "w", encoding="utf-8") as f:
                    json.dump(self.state, f, indent=4)
                self.last_file_time = os.path.getmtime(self.FILE_PATH)
                return

            if not os.path.exists(self.FILE_PATH):
                return

            current_mtime = os.path.getmtime(self.FILE_PATH)
            if current_mtime <= self.last_file_time:
                return

            with open(self.FILE_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            old_profile = self.state.get("frequency_profile", "balanced")
            self.state.update(data)
            self.last_file_time = current_mtime
            new_profile = self.state.get("frequency_profile", "balanced")
            if new_profile != old_profile:
                self._apply_profile(new_profile)
            else:
                self.update_texts()
        except Exception:
            pass

    def handle_keys(self):
        keys = event.getKeys()
        if "q" in keys:
            return False

        changed = False
        reinit_window = False

        if "f" in keys:
            self.state["fullscreen"] = not self.state["fullscreen"]
            reinit_window = True

        if "m" in keys:
            self.state["mode"] = "linear" if self.state["mode"] == "joint" else "joint"
            changed = True

        if "+" in keys or "-" in keys:
            delta = 5 if "+" in keys else -5
            target_list = (
                self.state["linear_steps"]
                if self.state["mode"] == "linear"
                else self.state["joint_steps"]
            )
            for i in range(len(target_list)):
                target_list[i] = max(0, min(100, target_list[i] + delta))
            changed = True

        if reinit_window:
            self.init_window()
            changed = True

        if changed:
            self.update_texts()
            self.sync_file_io(force_write=True)

        return True

    def draw_static_ui(self):
        self.cross.draw()
        self.mode_text.draw()
        self.profile_text.draw()
        self.step_text.draw()
        self.hint_text.draw()

    def _should_highlight(self, freq):
        detected_freq = self.state.get("last_detected_freq")
        detected_time = float(self.state.get("last_detected_time", 0.0) or 0.0)
        if detected_freq is None:
            return False
        if abs(float(detected_freq) - float(freq)) > 1e-6:
            return False
        return (time.time() - detected_time) <= self.feedback_duration

    def _has_detection_in_current_trial(self, trial_wall_time):
        detected_freq = self.state.get("last_detected_freq")
        detected_time = float(self.state.get("last_detected_time", 0.0) or 0.0)
        if detected_freq is None:
            return False
        return detected_time >= trial_wall_time

    def _has_adaptation_detection(self, probe_wall_time, target_freq):
        detected_freq = self.state.get("adaptation_detected_freq")
        detected_time = float(self.state.get("adaptation_detected_time", 0.0) or 0.0)
        if detected_freq is None:
            return False
        if detected_time < probe_wall_time:
            return False
        return abs(float(detected_freq) - float(target_freq)) <= 1e-6

    def _draw_adaptation_probe(self, freq, t, index, total):
        self.win.clearBuffer()
        self.cross.draw()
        self.adapt_info.text = f"快速适配 {index}/{total}  请注视中央方块"
        self.adapt_info.draw()
        self.adapt_rect.opacity = 0.5 * (1.0 + math.sin(2.0 * math.pi * freq * t))
        self.adapt_rect.draw()
        self.adapt_border.draw()
        self.adapt_label.draw()
        self.win.flip()

    def _select_profile_from_results(self, results):
        score_counter = {freq: 0.0 for freq in self.ADAPT_PROBE_FREQS}
        for item in results:
            if item["matched"]:
                score_counter[item["freq"]] += 2.0
            detected = item.get("detected")
            if detected in score_counter:
                score_counter[detected] += 0.75

        best_freq = max(
            score_counter,
            key=lambda freq: (score_counter[freq], -abs(freq - 12.4)),
        )
        if max(score_counter.values()) < 1.0:
            return "balanced"
        return self.ADAPT_PROFILE_MAP.get(best_freq, "balanced")

    def run_micro_adaptation(self):
        if not self.ENABLE_MICRO_ADAPTATION:
            return
        if self.state.get("adaptation_completed"):
            return

        self.state["frequency_profile"] = "balanced"
        self.state["adaptation_completed"] = False
        self.state["adaptation_detected_freq"] = None
        self.state["adaptation_detected_time"] = 0.0
        self._apply_profile("balanced")
        self.sync_file_io(force_write=True)

        results = []
        total = len(self.ADAPT_PROBE_FREQS)

        for index, freq in enumerate(self.ADAPT_PROBE_FREQS, start=1):
            rest_clock = core.Clock()
            while rest_clock.getTime() < self.ADAPT_REST_DURATION:
                if not self.handle_keys():
                    return False
                self.sync_file_io()
                self.win.clearBuffer()
                self.cross.color = "red"
                self.cross.draw()
                self.adapt_info.text = f"快速适配 {index}/{total}  准备开始"
                self.adapt_info.draw()
                self.adapt_label.text = "请保持注视中央"
                self.adapt_label.draw()
                self.win.flip()
                core.wait(0.01)

            trial_clock = core.Clock()
            stimulus_started = False
            probe_wall_time = None
            matched_hold_start = None

            while True:
                t = trial_clock.getTime() if stimulus_started else 0.0
                if stimulus_started and t >= self.ADAPT_TRIAL_DURATION:
                    break
                if not self.handle_keys():
                    return False
                self.sync_file_io()
                self.cross.color = "green"
                self.adapt_label.text = "请注视中央方块"
                self._draw_adaptation_probe(freq, t, index, total)

                if not stimulus_started:
                    marker = f"Adapt_Probe_Start_{freq:.1f}"
                    self.win.callOnFlip(self._push_marker, marker)
                    self.win.callOnFlip(trial_clock.reset)
                    stimulus_started = True
                    probe_wall_time = time.time()

                if probe_wall_time is not None and self._has_adaptation_detection(
                    probe_wall_time, freq
                ):
                    if matched_hold_start is None:
                        matched_hold_start = time.time()
                    elif time.time() - matched_hold_start >= self.ADAPT_SUCCESS_HOLD:
                        break
                else:
                    matched_hold_start = None

            self._push_marker("Adapt_Probe_End")
            self.sync_file_io()
            matched = self._has_adaptation_detection(probe_wall_time or 0.0, freq)
            detected_freq = self.state.get("adaptation_detected_freq")
            results.append({"freq": freq, "matched": matched, "detected": detected_freq})

        selected_profile = self._select_profile_from_results(results)
        self.state["frequency_profile"] = selected_profile
        self.state["adaptation_completed"] = True
        self.state["adaptation_detected_freq"] = None
        self.state["adaptation_detected_time"] = 0.0
        self._apply_profile(selected_profile)
        self.sync_file_io(force_write=True)

        show_clock = core.Clock()
        while show_clock.getTime() < 1.0:
            if not self.handle_keys():
                return False
            self.win.clearBuffer()
            self.cross.color = "green"
            self.cross.draw()
            self.adapt_info.text = f"已自动选择布局: {selected_profile}"
            self.adapt_info.draw()
            self.adapt_label.text = "即将进入正式实验"
            self.adapt_label.draw()
            self.win.flip()
            core.wait(0.01)

        return True

    def run(self):
        print("刺激界面已就绪，按任意键开始实验，q 退出，m 切换模式，f 全屏。")
        self.draw_static_ui()
        self.win.flip()
        event.waitKeys()

        if self.ENABLE_MICRO_ADAPTATION:
            print("开始快速微适配，将用三次中央注视自动选择频率布局。")
            if self.run_micro_adaptation() is False:
                self.win.close()
                core.quit()
                return

        clock = core.Clock()
        trial_count = 1

        while True:
            print(f"--- 第 {trial_count} 轮开始（休息中） ---")
            self.cross.color = "red"
            clock.reset()

            while clock.getTime() < self.REST_DURATION:
                if not self.handle_keys():
                    self.win.close()
                    core.quit()
                    return
                self.sync_file_io()
                self.win.clearBuffer()
                self.draw_static_ui()
                self.win.flip()
                core.wait(0.01)

            print("刺激中...")
            self.cross.color = "green"
            trial_clock = core.Clock()
            stimulus_started = False
            trial_wall_time = None
            detection_hold_start = None

            while True:
                t = trial_clock.getTime() if stimulus_started else 0.0
                if stimulus_started and t >= self.TRIAL_DURATION:
                    break
                if not self.handle_keys():
                    self.win.close()
                    core.quit()
                    return
                self.sync_file_io()

                self.win.clearBuffer()
                self.draw_static_ui()

                self.mode_rect.opacity = 0.5 * (
                    1.0 + math.sin(2.0 * math.pi * self.MODE_FREQ * t)
                )
                self.mode_rect.draw()
                self.mode_label.draw()

                current_elements = self.stim_elements[self.state["mode"]]
                for element in current_elements:
                    element["rect"].opacity = 0.5 * (
                        1.0 + math.sin(2.0 * math.pi * element["freq"] * t)
                    )
                    element["rect"].draw()
                    element["fixation"].draw()
                    if self._should_highlight(element["freq"]):
                        element["border"].opacity = 1.0
                        element["border"].draw()
                    element["label"].draw()

                if not stimulus_started:
                    self.win.callOnFlip(self._push_marker, "Trial_Start")
                    self.win.callOnFlip(trial_clock.reset)
                    stimulus_started = True
                    trial_wall_time = time.time()

                self.win.flip()

                if self.ADAPTIVE_TRIAL_END and trial_wall_time is not None:
                    if self._has_detection_in_current_trial(trial_wall_time):
                        if detection_hold_start is None:
                            detection_hold_start = time.time()
                        elif time.time() - detection_hold_start >= self.SUCCESS_HOLD_DURATION:
                            break
                    else:
                        detection_hold_start = None

            self._push_marker("Trial_End")
            self.win.flip()
            trial_count += 1


if __name__ == "__main__":
    app = SSVEPStimulator()
    app.run()
