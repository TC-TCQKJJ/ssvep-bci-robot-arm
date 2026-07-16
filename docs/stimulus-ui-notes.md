# 机械臂控制刺激界面优化方案

## 需求分析

用户需要控制机械臂，包含两套控制方法：
1. **关节控制**：控制6个舵机（包含夹爪开合），每个舵机需要两个方向（正转/反转），共12个频率
2. **直线运动**：控制XYZ三个方向，每个方向两个方向，加上夹爪开合，共8个频率

总计需要20个不同频率的闪烁块。

## 频率规划

SSVEP的有效频率范围通常在8-40Hz之间，选择频率时需注意：
- 避免频率过于接近（建议至少间隔0.5Hz）
- 避免谐波关系（如10Hz和20Hz）
- 选择易于诱发稳定脑电响应的频率

### 频率分配方案

#### 关节控制（12个频率）
| 舵机 | 正转频率 | 反转频率 |
|------|----------|----------|
| 舵机1 | 8.0Hz    | 8.5Hz    |
| 舵机2 | 9.0Hz    | 9.5Hz    |
| 舵机3 | 10.0Hz   | 10.5Hz   |
| 舵机4 | 11.0Hz   | 11.5Hz   |
| 舵机5 | 12.0Hz   | 12.5Hz   |
| 夹爪 | 13.0Hz   | 13.5Hz   |

#### 直线运动（8个频率）
| 方向 | 正方向频率 | 负方向频率 |
|------|------------|------------|
| X轴  | 14.0Hz     | 14.5Hz     |
| Y轴  | 15.0Hz     | 15.5Hz     |
| Z轴  | 16.0Hz     | 16.5Hz     |
| 夹爪 | 17.0Hz     | 17.5Hz     |

## 界面设计

### 布局方案

1. **模式切换**：在界面顶部添加模式切换按钮，可在"关节控制"和"直线运动"之间切换

2. **关节控制模式**：
   - 6个舵机控制区域，每个区域包含两个闪烁块（正转/反转）
   - 每个区域下方添加步进值调节滑块（0-100%）
   - 布局为3x2网格，美观且紧凑

3. **直线运动模式**：
   - 4个控制区域（X/Y/Z轴和夹爪），每个区域包含两个闪烁块
   - 每个区域下方添加步进值调节滑块（0-100%）
   - 布局为2x2网格，简洁明了

### 视觉设计

- **闪烁块样式**：使用不同颜色区分不同舵机/方向，提高辨识度
- **大小**：闪烁块大小适中，确保视觉刺激清晰
- **间距**：适当的间距，避免视觉干扰
- **背景**：深色背景，减少视觉疲劳
- **状态指示**：实时显示当前模式和步进值

## 算法修改

### 1. 频率生成

修改刺激生成算法，支持20个不同频率的闪烁块：

```python
# 关节控制频率
joint_frequencies = [
    [8.0, 8.5],   # 舵机1
    [9.0, 9.5],   # 舵机2
    [10.0, 10.5], # 舵机3
    [11.0, 11.5], # 舵机4
    [12.0, 12.5], # 舵机5
    [13.0, 13.5]  # 夹爪
]

# 直线运动频率
linear_frequencies = [
    [14.0, 14.5], # X轴
    [15.0, 15.5], # Y轴
    [16.0, 16.5], # Z轴
    [17.0, 17.5]  # 夹爪
]
```

### 2. 模式切换

添加模式切换功能，根据当前模式显示不同的闪烁块：

```python
# 模式切换逻辑
current_mode = "joint"  # 默认为关节控制模式

def switch_mode(mode):
    global current_mode
    current_mode = mode
    # 更新界面显示
    update_stimuli_display()

# 更新刺激显示
def update_stimuli_display():
    if current_mode == "joint":
        # 显示关节控制刺激
        display_joint_stimuli()
    else:
        # 显示直线运动刺激
        display_linear_stimuli()
```

### 3. 步进值调节

添加步进值调节功能，允许用户调整每个指令的执行幅度：

```python
# 步进值存储
joint_steps = [50] * 6  # 6个舵机的步进值，默认50%
linear_steps = [50] * 4  # 4个直线运动的步进值，默认50%

def update_step(servo_index, value):
    if current_mode == "joint":
        joint_steps[servo_index] = value
    else:
        linear_steps[servo_index] = value
```

### 4. 刺激显示

修改刺激显示算法，确保闪烁块按照指定频率闪烁：

```python
# 计算闪烁状态
def calculate_flash_state(frequency, current_time):
    # 根据频率计算当前应该闪烁的状态
    phase = (current_time * frequency) % 1
    return phase < 0.5  # 50%占空比

# 更新所有闪烁块
def update_all_flashes():
    current_time = time.time()
    if current_mode == "joint":
        for i, (freq1, freq2) in enumerate(joint_frequencies):
            # 更新正转闪烁块
            flash1 = calculate_flash_state(freq1, current_time)
            update_flash_block(f"joint_{i}_forward", flash1)
            # 更新反转闪烁块
            flash2 = calculate_flash_state(freq2, current_time)
            update_flash_block(f"joint_{i}_backward", flash2)
    else:
        for i, (freq1, freq2) in enumerate(linear_frequencies):
            # 更新正方向闪烁块
            flash1 = calculate_flash_state(freq1, current_time)
            update_flash_block(f"linear_{i}_forward", flash1)
            # 更新负方向闪烁块
            flash2 = calculate_flash_state(freq2, current_time)
            update_flash_block(f"linear_{i}_backward", flash2)
```

## 实现步骤

1. **修改1_stimulus_lsl.py**：
   - 添加关节控制和直线运动的频率定义
   - 实现模式切换功能
   - 添加步进值调节功能
   - 更新刺激显示算法

2. **修改3_main_bci_controller.py**：
   - 添加对20个频率的支持
   - 实现模式识别逻辑
   - 添加步进值应用逻辑

3. **测试验证**：
   - 验证所有频率的闪烁是否正确
   - 测试模式切换功能
   - 验证步进值调节是否有效
   - 测试系统整体性能

## 预期效果

- **界面美观**：布局合理，视觉效果良好
- **操作便捷**：模式切换方便，步进值调节直观
- **性能稳定**：频率识别准确，响应速度快
- **功能完整**：满足机械臂控制的所有需求

## 注意事项

- 确保频率选择在SSVEP的有效范围内
- 避免频率过于接近导致识别错误
- 优化界面布局，减少视觉疲劳
- 确保系统响应速度满足实时控制需求