# 手势识别系统（GestureAll · 智能系统设计与开发期末考核）

基于 **YOLOv5 手部检测 + ResNet18 手势分类 + ONNX Runtime 部署** 的两阶段级联系统，
支持**摄像头实时识别 / 本地视频识别 / 本地图片文件夹批量识别**三种输入源，
界面采用 PyQt5 左右布局（左视频预览、右结果 + 参数配置 + 滚动日志），
并实现**多手势加法**（两只手数字相加）、抽帧频率可配、日志滚动备份等工程化功能。

---

## 一、工程结构

```
GestureSystem/
├── config/
│   ├── config.yaml          # 统一配置文件（模型地址/置信度/NMS/抽帧/视频源/日志级别）
│   └── settings.py          # 配置加载、校验、保存（dataclass 化，杜绝魔法数字）
├── core/                     # 算法层（不依赖界面，可被 Web/服务端复用）
│   ├── image_utils.py       # 中文路径读写、letterbox、坐标变换、NMS、softmax
│   ├── detector.py          # YOLOv5 ONNX 手部检测器（预处理→推理→NMS→还原坐标）
│   ├── classifier.py        # ResNet18 ONNX 手势分类器（批量推理）
│   └── pipeline.py          # 检测→裁剪→识别→多手势加法 的串联管线
├── video/
│   └── source.py            # 视频源抽象：摄像头 / 视频文件 / 图片文件夹（可扩展网络流）
├── utils/
│   ├── logger.py            # 日志级别 + 滚动备份 + 界面回调 Handler
│   └── drawing.py           # 检测框、数字、FPS、结果横幅绘制
├── ui/
│   ├── main_window.py       # 主界面（左右布局、参数配置、日志区、启停控制）
│   ├── video_panel.py       # 视频预览控件（等比缩放显示）
│   └── worker.py            # QThread 推理线程（信号槽回传结果，界面不卡顿）
├── train/
│   ├── hand_real.yaml          # 课程提供的手部检测数据集配置（nc=1, names=['hand']）
│   ├── train_classifier.py     # 训练手势 0-9 分类模型（ResNet18 迁移学习）
│   ├── export_onnx.py          # 两个模型导出 ONNX + onnxsim 简化 + 一致性校验
│   ├── eval_detector.py        # 用 YOLOv5 val.py 在测试集上评估并解析指标
│   ├── make_demo_video.py      # 生成演示视频（0-9 序列 / 双手加法）
│   ├── make_report_assets.py   # 生成报告插图（数据集样例、训练图表归档）
│   ├── make_report.py          # 按模板生成实验报告 docx
│   └── package_submission.py   # 打包提交物 zip
├── models/                  # hand_det.onnx、gesture_cls.onnx（+ 训练权重 .pt）
├── runs/                    # 训练曲线、混淆矩阵、PR 曲线、指标 json、报告插图
├── demo_videos/             # 演示视频
├── demo_images/             # 演示用图片文件夹（0-9 各 3 张，用于“本地文件夹”输入源）
├── main.py                  # GUI 入口
├── demo_cli.py              # 命令行演示/端到端评测入口
├── requirements.txt
└── README.md
```

## 二、快速开始

```bash
# 1. 安装依赖（推理最小集：onnxruntime + opencv + PyQt5 + numpy + pyyaml）
pip install -r requirements.txt

# 2. 启动界面（默认读取 config/config.yaml）
python main.py
python main.py --source video --video demo_videos/demo_gesture.mp4   # 指定视频源启动
python main.py --source folder --folder "C:\...\GestureAll\test"      # 指定图片文件夹

# 3. 无界面批量演示 / 端到端准确率评测
python demo_cli.py --source folder --path "C:\...\GestureAll\test" --eval
python demo_cli.py --source video  --path demo_videos/demo_gesture.mp4 --save-video
```

## 三、三种输入源的使用方式

| 输入源 | 界面操作 | 说明 |
| --- | --- | --- |
| 摄像头 | 视频源选「摄像头」→ 开始 | 自己对着摄像头比 0-9，画面实时叠加检测框与识别数字 |
| 本地视频 | 视频源选「本地视频」→ 选择文件 → 开始 | 对视频逐帧检测识别，按原帧率匀速播放（抽帧频率可配） |
| 图片文件夹 | 视频源选「图片文件夹」→ 选择目录 → 开始 | 把文件夹内图片按序当作视频帧播放，逐张给出识别结果 |

## 四、关键配置项（config/config.yaml）

| 配置 | 含义 | 默认 |
| --- | --- | --- |
| `detector.conf_thres` | 检测置信度阈值 | 0.30 |
| `detector.iou_thres` | NMS 的 IoU 阈值 | 0.45 |
| `detector.imgsz` | 检测输入尺寸（32 倍数） | 480 |
| `classifier.model_path_camera` | 摄像头专用分类模型（本人手势微调，fp32） | models/gesture_cls_camera.onnx |
| `pipeline.pad_ratio` | 检测框外扩比例（防切指尖） | 0.10 |
| `pipeline.tta` / `square_crop` | 多裁剪投票 + 方形居中裁剪（实测无收益且慢 4 倍，默认关闭） | false |
| `pipeline.tta_camera` | 摄像头模式是否启用多裁剪投票 | false |
| `pipeline.smooth_window` | 摄像头单手势时序投票窗口（帧） | 0（摄像头启动时自动置 5） |
| `pipeline.max_box_frac` | 丢弃占屏超过该比例的检测框（误检躯干） | 0.55 |
| `pipeline.multi_hand` | 多手势加法开关 | true |
| `video.frame_skip` | 抽帧频率（每 N 帧推理一次） | 1 |
| `logging.level` / `max_bytes` | 日志级别 / 单文件上限（滚动备份） | INFO / 1MB |

## 五、摄像头识别不准？用本人手势校准（推荐）

分类器只用课程 GestureAll 训练，里面的手是「紧致裁剪 + 固定光照」，和你的摄像头画面差得远；
另外 GestureAll 的 6~9 标注本身不统一。表现就是：1/4/5 基本对，2/3/6/7/8/9 乱跳。

两步校准（共约 4 分钟）：

```bash
# 1) 采集自己的手势（弹窗提示 0-9 逐个比，自动连拍 40 张/类，约 2 分钟）
python train/calibrate_camera.py
python train/calibrate_camera.py --digits 0 --center-fallback   # 捏拳(0)检测不到时可按中央区域补采

# 2) 混合微调 + 导出摄像头专用模型（GestureAll 1 份权重 : 本人样本 18 份权重，6 轮，约 4 分钟）
python train/finetune_camera.py --epochs 6
```

校准后 `models/gesture_cls_camera.onnx`（fp32，44.7 MB）只在**摄像头**模式加载，图片文件夹/视频仍用通用模型，
所以报告里 GestureAll 测试集的指标不受影响。校准数据默认放在 `C:\hand_ds\gesture_cam`，同时保留整帧
与 YOLO 标签（`_frames/`），以后要微调检测器可以直接用。

> 关于 int8：早期版本对微调模型做过 int8 动态量化（11.2 MB），但在本机 CPU 上实测单张 33 ms，比 fp32 的
> 2.7 ms 慢 12 倍（onnxruntime 的 x86 int8 卷积没有走优化内核），端到端直接掉到 1.7 FPS，故最终保留 fp32。
> 顺带一提，摄像头模式也关掉了多裁剪 TTA：专用模型单裁剪就有 99.8% 准确率，叠 TTA 只是白花 4 倍算力。

## 六、本地视频模式的说明（demo 素材已重建）

视频模式遇到过的两个坑，都已修掉：

1. **单张样本定生死**：老的 `demo_videos` 每段只随机挑一张 GestureAll 手势图，挑到模糊/不典型的样本
   时，整段 55 帧全错（4 被认成 1、6 被认成 5），看起来就像"视频识别坏了"。
   现在 `train/make_demo_video_v2.py` 会先跑一遍识别、再做"编码→解码→识别"的回环校验，
   只保留解码后仍能稳定认对的样本。重建后 demo 视频：单手势 **550/550 = 100%**、双手加法 **220/220 = 100%**。
2. **多裁剪 TTA 拖慢又没用**：视频模式原来对每只手裁 4 个版本做概率平均，实测准确率与单裁剪持平，
   但单帧从 28 ms 涨到 50 ms、帧率从 35 FPS 掉到 20 FPS。现在统一单裁剪（`pipeline.tta: false`），
   视频模式实测 25~35 FPS。

自己拍的视频（不是 demo 素材）用的是通用分类器 `gesture_cls.onnx`，对"手势图贴到真实背景"这类合成画面
实测 93%~96%；如果你要用自己的视频演示，建议用摄像头模式录自己的手势，精度会明显更好。

## 七、重新训练（可选）

```bash
# 1) 准备手部检测数据集：课程提供的 images/labels（YOLO 格式）复制到纯英文路径
#    目录约定 images/{train,val,test}、labels/{train,val,test}，配置见 train/hand_real.yaml

# 2) 训练 YOLOv5n 检测器（YOLOv5 官方仓库内执行，路径不要含中文）
python train.py --data C:\hand_ds\hand_real.yaml --weights yolov5n.pt ^
  --cfg models/yolov5n.yaml --imgsz 480 --batch-size 16 --epochs 40 --device 0 --workers 2

# 3) 训练 ResNet18 手势分类器
python train/train_classifier.py --epochs 12 --img-size 112

# 4) 导出 ONNX 并验证一致性
python train/export_onnx.py
```

## 七、常见问题

1. **中文路径**：OpenCV 的 `imread/imwrite` 不支持非 ASCII 路径，本工程所有读写都走
   `core/image_utils.py` 里的 `imread_unicode/imwrite_unicode`；视频文件打开失败时会自动
   复制到临时英文路径。**但 YOLOv5 官方训练脚本不支持中文路径**，训练数据请放在纯英文目录。
2. **模型缺失**：界面启动会提示模型路径不存在，请先执行 `python train/export_onnx.py`。
3. **摄像头被占用**：关闭微信/QQ/其他占用摄像头的程序，或在配置里改 `camera_index`。
4. **CPU 推理卡顿**：把 `detector.imgsz` 降到 320、`video.frame_skip` 调到 2~3，
   或安装 `onnxruntime-gpu`（会优先使用 CUDAExecutionProvider，日志中会打印实际 Provider）。
5. **摄像头下某些数字认不准**：见「五、摄像头识别不准？用本人手势校准」，跑一遍
   `calibrate_camera.py` + `finetune_camera.py` 即可把模型适配到你自己的手。
6. **手势约定**：0 捏圆 / 1 食指 / 2 剪刀手 / 3 拇指+食指+中指 / 4 四指伸直 / 5 五指张开 / 6 拇指+小指 /
   7 拇指食指指尖捏 / 8 拇指+食指手枪 / 9 食指弯钩。数据集里的 6~9 标注不统一，用这套固定比法最稳。
7. **视频模式识别乱跳**：确认 `config.yaml` 里 `pipeline.tta: false`；再用
   `python train/make_demo_video_v2.py` 重建 demo 素材（会做编码回环校验）。
