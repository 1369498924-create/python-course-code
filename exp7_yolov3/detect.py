# -*- coding: utf-8 -*-
"""模型预览与检测入口（对应教材 12.2.4，detect.py）。

对验证码图片逐张检测，画出文字位置边界框与置信度，结果保存到 runs/detect/。

用法:
    python detect.py --weights runs/train/exp7/weights/best.pt --source dataset/infer
"""

import argparse
from pathlib import Path

import torch

from models.yolo import Model
from utils.datasets import LoadImages
from utils.general import (non_max_suppression, scale_coords, increment_path,
                           make_divisible, imwrite_unicode)
from utils.torch_utils import select_device
from utils.plots import draw_detections


def parse_opt():
    p = argparse.ArgumentParser(description='YOLOv3 验证码识别预览')
    p.add_argument('--weights', type=str, default='runs/train/exp7/weights/best.pt')
    p.add_argument('--source', type=str, default='dataset/infer')
    p.add_argument('--img-size', type=int, default=320)
    p.add_argument('--conf-thres', type=float, default=0.5,
                   help='置信度阈值：本数据集目标密集，低于 0.4 会画出较多重复框')
    p.add_argument('--iou-thres', type=float, default=0.3,
                   help='NMS 的 IoU 阈值：验证码文字密集，偏小一些能压掉重复框')
    p.add_argument('--device', default='')
    p.add_argument('--name', type=str, default='exp7')
    p.add_argument('--save-txt', action='store_true', help='同时保存框坐标 txt')
    return p.parse_args()


def main():
    opt = parse_opt()
    opt.img_size = make_divisible(opt.img_size, 32)
    device = select_device(opt.device)

    if not Path(opt.weights).is_file():
        raise FileNotFoundError(f'找不到权重文件: {opt.weights}，请先运行 train.py 或指定 --weights')

    ckpt = torch.load(opt.weights, map_location=device, weights_only=False)
    nc = ckpt.get('nc', 1)
    names = ckpt.get('names', ['chinese'])
    model = Model(ckpt.get('cfg', 'models/yolov3-captcha.yaml'), nc=nc).to(device)
    model.load_state_dict(ckpt['model'])
    model.eval()

    loader = LoadImages(opt.source, img_size=opt.img_size)
    save_dir = increment_path(Path('runs') / 'detect' / opt.name, exist_ok=False)
    (save_dir / 'labels').mkdir(parents=True, exist_ok=True)

    n_det = 0
    print(f'\n检测目录: {opt.source}，共 {len(loader)} 张图片\n')
    with torch.no_grad():
        for path, img, img0, ratio, pad in loader:
            img = img.unsqueeze(0).to(device)
            out = model(img)[0]
            det = non_max_suppression(out, conf_thres=opt.conf_thres,
                                      iou_thres=opt.iou_thres)[0]
            if det.shape[0]:
                # letterbox 图 -> 原图，用实际的横向/纵向缩放比
                sx = (img.shape[3] - 2 * pad[0]) / img0.shape[1]
                sy = (img.shape[2] - 2 * pad[1]) / img0.shape[0]
                det[:, :4] = scale_coords(img.shape[2:], det[:, :4], img0.shape,
                                          ratio_pad=((sx, sy), pad))
            img_draw = draw_detections(img0, det, names)
            n_det += det.shape[0]

            stem = Path(path).stem
            imwrite_unicode(save_dir / f'{stem}.jpg', img_draw)   # 兼容中文路径
            if opt.save_txt and det.shape[0]:
                with open(save_dir / 'labels' / f'{stem}.txt', 'w', encoding='utf-8') as f:
                    for *box, conf, cls in det.tolist():
                        f.write(f'{int(cls)} {conf:.4f} ' + ' '.join(f'{v:.2f}' for v in box) + '\n')
            print(f'{stem}.jpg: 检测到 {det.shape[0]} 个文字目标')

    print(f'\n完成，结果保存于: {save_dir}，共检测到 {n_det} 个目标')


if __name__ == '__main__':
    main()
