# -*- coding: utf-8 -*-
"""数据准备：XML 标注 -> YOLO txt 格式，并划分训练集 / 验证集。

对应教材 12.2.2 训练集的获取和数据标注：
- LabelImg 导出的 XML 中包含目标路径、位置、分类、大小等属性；
- 本脚本把 XML 中的有效位置与分类信息提取出来，转为 YOLO 训练所需的
  ``class cx cy w h``（归一化）文本格式；
- 按比例（默认 15%）划分验证集，生成 train.txt / valid.txt 与数据集配置 yaml。

用法:
    python prepare_data.py --dataset dataset --val-ratio 0.15 --seed 42
"""

import argparse
import os
import random
import xml.etree.ElementTree as ET
from pathlib import Path

# XML 中的类名 -> YOLO 类别序号（本实验为单类验证码文字）
CLASS_MAP = {'hanzi': 0, 'chinese': 0, 'char': 0}
CLASS_NAMES = ['chinese']


def convert_xml(xml_path, img_w, img_h):
    """解析单个 XML，返回 YOLO 标注行列表: 'cls cx cy w h'（归一化）。"""
    root = ET.parse(xml_path).getroot()
    size = root.find('size')
    if size is not None:
        img_w = int(size.find('width').text) or img_w
        img_h = int(size.find('height').text) or img_h
    rows = []
    for obj in root.iter('object'):
        name = obj.find('name').text.strip()
        cls = CLASS_MAP.get(name, 0)
        box = obj.find('bndbox')
        xmin = float(box.find('xmin').text)
        ymin = float(box.find('ymin').text)
        xmax = float(box.find('xmax').text)
        ymax = float(box.find('ymax').text)
        xmin, xmax = min(xmin, xmax), max(xmin, xmax)
        ymin, ymax = min(ymin, ymax), max(ymin, ymax)
        if xmax <= xmin or ymax <= ymin:
            continue
        cx = (xmin + xmax) / 2 / img_w
        cy = (ymin + ymax) / 2 / img_h
        w = (xmax - xmin) / img_w
        h = (ymax - ymin) / img_h
        cx, cy, w, h = [min(max(v, 0.0), 1.0) for v in (cx, cy, w, h)]
        rows.append(f'{cls} {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}')
    return rows


def parse_opt():
    p = argparse.ArgumentParser(description='验证码数据集准备')
    p.add_argument('--dataset', type=str, default='dataset')
    p.add_argument('--images', type=str, default='images', help='图像子目录名')
    p.add_argument('--labels', type=str, default='labels', help='标签输出子目录名')
    p.add_argument('--annotations', type=str, default='annotations_xml', help='XML 标注子目录名')
    p.add_argument('--val-ratio', type=float, default=0.15)
    p.add_argument('--seed', type=int, default=42)
    return p.parse_args()


def main():
    opt = parse_opt()
    base = Path(opt.dataset)
    img_dir = base / opt.images
    lbl_dir = base / opt.labels
    xml_dir = base / opt.annotations
    lbl_dir.mkdir(parents=True, exist_ok=True)

    images = sorted([f for f in os.listdir(img_dir) if f.lower().endswith(('.jpg', '.jpeg', '.png'))])
    print(f'发现图像 {len(images)} 张')

    converted, skipped = 0, 0
    for img_name in images:
        stem = Path(img_name).stem
        xml_path = xml_dir / f'{stem}.xml'
        lbl_path = lbl_dir / f'{stem}.txt'
        if xml_path.is_file():
            rows = convert_xml(str(xml_path), img_w=344, img_h=384)
            if rows:
                lbl_path.write_text('\n'.join(rows) + '\n', encoding='utf-8')
                converted += 1
            else:
                skipped += 1
        elif not lbl_path.is_file():
            skipped += 1
            print(f'  缺少标注: {stem}')

    # 划分训练 / 验证集
    random.seed(opt.seed)
    random.shuffle(images)
    n_val = max(1, int(len(images) * opt.val_ratio))
    val_set = images[:n_val]
    train_set = images[n_val:]

    def write_list(name, files):
        lines = [f'{opt.images}/{f}' for f in files]
        (base / name).write_text('\n'.join(lines) + '\n', encoding='utf-8')

    write_list('train.txt', train_set)
    write_list('valid.txt', val_set)

    (base / 'captcha.names').write_text('\n'.join(CLASS_NAMES) + '\n', encoding='utf-8')
    yaml_text = (
        f'train: train.txt\n'
        f'val: valid.txt\n'
        f'nc: {len(CLASS_NAMES)}\n'
        f'names: {CLASS_NAMES}\n'
    )
    (base / 'captcha.yaml').write_text(yaml_text, encoding='utf-8')

    print(f'\nXML 转 YOLO 标签: {converted} 张, 跳过 {skipped} 张')
    print(f'训练集: {len(train_set)} 张, 验证集: {len(val_set)} 张')
    print(f'配置文件: {base / "captcha.yaml"}')


if __name__ == '__main__':
    main()
