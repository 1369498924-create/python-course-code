# -*- coding: utf-8 -*-
"""模型测试与精度评估入口（对应教材 12.2.4 模型的测试与预览）。

在验证集上计算 Precision / Recall / mAP@0.5。

用法:
    python test.py --weights runs/train/exp7/weights/best.pt --data dataset/captcha.yaml
"""

import argparse
from pathlib import Path

import yaml
import torch
from torch.utils.data import DataLoader

from models.yolo import Model
from utils.datasets import LoadImagesAndLabels
from utils.general import make_divisible
from utils.torch_utils import select_device
from train import validate


def parse_opt():
    p = argparse.ArgumentParser(description='YOLOv3 验证码识别测试')
    p.add_argument('--weights', type=str, default='runs/train/exp7/weights/best.pt')
    p.add_argument('--data', type=str, default='dataset/captcha.yaml')
    p.add_argument('--batch-size', type=int, default=8)
    p.add_argument('--img-size', type=int, default=320)
    p.add_argument('--device', default='')
    p.add_argument('--workers', type=int, default=2)
    p.add_argument('--conf-thres', type=float, default=0.001,
                   help='mAP 统计时需取很低阈值；只看部署效果可调高到 0.25')
    p.add_argument('--iou-thres', type=float, default=0.5)
    return p.parse_args()


def main():
    opt = parse_opt()
    opt.img_size = make_divisible(opt.img_size, 32)
    device = select_device(opt.device, batch_size=opt.batch_size)

    with open(opt.data, encoding='utf-8') as f:
        data = yaml.safe_load(f)
    base = Path(opt.data).parent
    val_path = str(base / data['val'])
    nc, names = data['nc'], data['names']

    ckpt = torch.load(opt.weights, map_location=device, weights_only=False)
    model = Model(ckpt.get('cfg', 'models/yolov3-captcha.yaml'), nc=nc).to(device)
    model.load_state_dict(ckpt['model'])
    model.eval()

    val_set = LoadImagesAndLabels(val_path, img_size=opt.img_size, augment=False)
    loader = DataLoader(val_set, batch_size=opt.batch_size, shuffle=False,
                        num_workers=opt.workers, collate_fn=LoadImagesAndLabels.collate_fn)

    precision, recall, map50 = validate(model, loader, device, nc,
                                        conf_thres=opt.conf_thres, iou_thres=opt.iou_thres)
    print('\n===== 测试结果 =====')
    print(f'类别: {names}')
    print(f'Precision: {precision:.4f}')
    print(f'Recall:    {recall:.4f}')
    print(f'mAP@0.5:   {map50:.4f}')


if __name__ == '__main__':
    main()
