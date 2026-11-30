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
| `detector.conf_thres` | 检测置信度阈值 | 0.35 |
| `detector.iou_thres` | NMS 的 IoU 阈值 | 0.45 |
| `detector.imgsz` | 检测输入尺寸（32 倍数） | 416 |
| `pipeline.pad_ratio` | 检测框外扩比例（防切指尖） | 0.10 |
| `pipeline.multi_hand` | 多手势加法开关 | true |
| `video.frame_skip` | 抽帧频率（每 N 帧推理一次） | 1 |
| `logging.level` / `max_bytes` | 日志级别 / 单文件上限（滚动备份） | INFO / 1MB |

## 五、重新训练（可选）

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

## 六、常见问题

1. **中文路径**：OpenCV 的 `imread/imwrite` 不支持非 ASCII 路径，本工程所有读写都走
   `core/image_utils.py` 里的 `imread_unicode/imwrite_unicode`；视频文件打开失败时会自动
   复制到临时英文路径。**但 YOLOv5 官方训练脚本不支持中文路径**，训练数据请放在纯英文目录。
2. **模型缺失**：界面启动会提示模型路径不存在，请先执行 `python train/export_onnx.py`。
3. **摄像头被占用**：关闭微信/QQ/其他占用摄像头的程序，或在配置里改 `camera_index`。
4. **CPU 推理卡顿**：把 `detector.imgsz` 降到 320、`video.frame_skip` 调到 2~3，
   或安装 `onnxruntime-gpu`（会优先使用 CUDAExecutionProvider，日志中会打印实际 Provider）。
