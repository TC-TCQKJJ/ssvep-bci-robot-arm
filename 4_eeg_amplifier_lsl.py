import os
import time
import ctypes
from ctypes import c_void_p, c_char_p, c_int, c_float, c_uint, POINTER, Structure
from pylsl import StreamInfo, StreamOutlet

# 配置参数
SERVER_IP = os.getenv("EEG_SERVER_IP", "127.0.0.1")
SERVER_PORT = int(os.getenv("EEG_SERVER_PORT", "9001"))
CHANNELS = 8                # 通道数
SAMPLE_RATE = 250           # 采样率 (Hz)
DLL_PATH = os.getenv("EEG_RECEIVER_DLL", "./vendor/EEGReceiver.dll")

# 定义EEGFrame结构体
class EEGFrame(Structure):
    _fields_ = [
        ("channels", POINTER(c_float)),
        ("channel_count", c_int),
        ("trigger", c_int),
        ("frame_index", c_uint)
    ]

# 加载DLL
try:
    eeg_lib = ctypes.CDLL(DLL_PATH)
except Exception as e:
    print(f"无法加载DLL文件: {DLL_PATH}")
    print(f"错误信息: {e}")
    print("请确保EEGRelay.exe已运行，并且DLL文件路径正确")
    exit(1)

# 定义DLL函数原型
eeg_lib.eeg_create.argtypes = []
eeg_lib.eeg_create.restype = c_void_p

eeg_lib.eeg_destroy.argtypes = [c_void_p]
eeg_lib.eeg_destroy.restype = None

eeg_lib.eeg_init.argtypes = [c_void_p, c_char_p, c_int, c_int, c_int]
eeg_lib.eeg_init.restype = c_int

eeg_lib.eeg_connect.argtypes = [c_void_p]
eeg_lib.eeg_connect.restype = c_int

eeg_lib.eeg_disconnect.argtypes = [c_void_p]
eeg_lib.eeg_disconnect.restype = None

eeg_lib.eeg_read_all.argtypes = [c_void_p, POINTER(c_int)]
eeg_lib.eeg_read_all.restype = POINTER(EEGFrame)

eeg_lib.eeg_free_frames.argtypes = [POINTER(EEGFrame), c_int]
eeg_lib.eeg_free_frames.restype = None

eeg_lib.eeg_get_error.argtypes = [c_void_p]
eeg_lib.eeg_get_error.restype = c_char_p

# 封装EEGReceiver类
class EEGReceiver:
    def __init__(self, dll_path):
        self.handle = None

    def init(self, ip, port, channels, buffer_size=1000):
        """初始化接收器"""
        self.handle = eeg_lib.eeg_create()
        if not self.handle:
            return False
        return eeg_lib.eeg_init(
            self.handle,
            ip.encode('utf-8'),
            port,
            channels,
            buffer_size
        ) == 0

    def connect(self):
        """连接到服务器"""
        if not self.handle:
            return False
        return eeg_lib.eeg_connect(self.handle) == 0

    def disconnect(self):
        """断开连接"""
        if self.handle:
            eeg_lib.eeg_disconnect(self.handle)

    def destroy(self):
        """销毁实例"""
        if self.handle:
            eeg_lib.eeg_destroy(self.handle)
            self.handle = None

    def read_all(self):
        """读取所有可用帧"""
        if not self.handle:
            return []

        count = c_int(0)
        frames_ptr = eeg_lib.eeg_read_all(self.handle, ctypes.byref(count))

        if not frames_ptr or count.value == 0:
            return []

        result = []
        for i in range(count.value):
            frame = frames_ptr[i]
            channels = []
            for j in range(frame.channel_count):
                channels.append(frame.channels[j])
            result.append({
                'channels': channels,
                'trigger': frame.trigger,
                'frame_index': frame.frame_index
            })

        # 释放DLL分配的内存
        eeg_lib.eeg_free_frames(frames_ptr, count.value)

        return result

    def get_error(self):
        """获取错误信息"""
        if not self.handle:
            return "未初始化"
        return eeg_lib.eeg_get_error(self.handle).decode('utf-8')

# 初始化LSL流
info = StreamInfo('EEG', 'EEG', CHANNELS, SAMPLE_RATE, 'float32', 'eeg_amplifier_001')
outlet = StreamOutlet(info)

print("正在连接到8通道脑电采集放大器...")
print(f"DLL路径: {DLL_PATH}")

# 初始化EEG接收器
receiver = EEGReceiver(DLL_PATH)

if receiver.init(SERVER_IP, SERVER_PORT, CHANNELS):
    if receiver.connect():
        print("已成功连接到脑电采集放大器！")
        print("正在发送EEG信号到LSL流...")
        print("按 Ctrl+C 停止")

        try:
            while True:
                # 读取所有可用帧
                frames = receiver.read_all()

                for frame in frames:
                    # 提取通道数据并发送到LSL流
                    eeg_data = frame['channels']
                    outlet.push_sample(eeg_data)

                # 短暂延迟，避免CPU占用过高
                time.sleep(0.001)

        except KeyboardInterrupt:
            print("\n程序已停止")
        finally:
            # 断开连接
            receiver.disconnect()
            receiver.destroy()
    else:
        print("连接失败:", receiver.get_error())
        receiver.destroy()
else:
    print("初始化失败:", receiver.get_error())
    receiver.destroy()
