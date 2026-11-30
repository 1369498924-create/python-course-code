import xml.etree.ElementTree as ET
import os
import shutil
import random

# 只转换前 1200 张图，先保证在本机 CPU 上能跑通；想用更多图就改大这个数
MAX_IMAGES = 1200

def convert(size, box):
    """
    将VOC格式的边界框坐标转换为YOLO格式
    size: (图像宽度, 图像高度)
    box: (xmin, xmax, ymin, ymax) 像素坐标
    返回: (x_center, y_center, width, height) 归一化坐标
    """
    dw = 1.0 / size[0]
    dh = 1.0 / size[1]
    x = (box[0] + box[1]) / 2.0
    y = (box[2] + box[3]) / 2.0
    w = box[1] - box[0]
    h = box[3] - box[2]
    x = x * dw
    w = w * dw
    y = y * dh
    h = h * dh
    return (x, y, w, h)

def convert_annotation(xml_file, txt_file, image_width, image_height, classes):
    """
    转换单个XML标注文件为YOLO TXT格式
    """
    tree = ET.parse(xml_file)
    root = tree.getroot()

    with open(txt_file, 'w') as f:
        for obj in root.findall('object'):
            # 获取类别名称
            class_name = obj.find('name').text
            if class_name not in classes:
                continue
            class_id = classes.index(class_name)

            # 获取边界框坐标，限制在图片范围内防止越界
            bbox = obj.find('bndbox')
            xmin = max(0, float(bbox.find('xmin').text))
            xmax = min(image_width, float(bbox.find('xmax').text))
            ymin = max(0, float(bbox.find('ymin').text))
            ymax = min(image_height, float(bbox.find('ymax').text))

            # 转换为YOLO格式
            box = convert((image_width, image_height), (xmin, xmax, ymin, ymax))
            f.write(f"{class_id} {box[0]:.6f} {box[1]:.6f} {box[2]:.6f} {box[3]:.6f}\n")

def prepare_yolo_dataset(yolo_output, voc_path, classes, train_ratio, val_ratio, test_ratio):
    """
    主函数：将VOC2007数据集转换为YOLO格式
    """
    # 创建YOLO数据集目录结构
    images_dir = os.path.join(yolo_output, 'images')
    labels_dir = os.path.join(yolo_output, 'labels')
    for split in ['train', 'val', 'test']:
        os.makedirs(os.path.join(images_dir, split), exist_ok=True)
        os.makedirs(os.path.join(labels_dir, split), exist_ok=True)

    # 读取VOC的图像列表
    voc_images_dir = os.path.join(voc_path, 'JPEGImages')
    voc_annotations_dir = os.path.join(voc_path, 'Annotations')

    if not os.path.isdir(voc_images_dir):
        raise FileNotFoundError(f"找不到 VOC2007 图片目录：{voc_images_dir}")

    # 获取所有图像文件名（不含扩展名）
    all_images = [f.replace('.jpg', '') for f in os.listdir(voc_images_dir) if f.endswith('.jpg')]
    print(f"总图像数: {len(all_images)}")

    # 固定随机种子，保证每次划分结果一致；只取 MAX_IMAGES 张
    random.seed(42)
    random.shuffle(all_images)
    all_images = all_images[:MAX_IMAGES]
    print(f"本次使用图像数: {len(all_images)}")
    total = len(all_images)
    train_end = int(total * train_ratio)
    val_end = int(total * (train_ratio + val_ratio))

    splits = {
        'train': all_images[:train_end],
        'val': all_images[train_end:val_end],
        'test': all_images[val_end:]
    }

    for split_name, image_list in splits.items():
        print(f"{split_name}: {len(image_list)} 张图像")

        for img_name in image_list:
            src_img = os.path.join(voc_images_dir, f"{img_name}.jpg")
            src_xml = os.path.join(voc_annotations_dir, f"{img_name}.xml")

            # 没有对应 XML 标注的图片直接跳过
            if not os.path.exists(src_xml):
                print(f"警告: 找不到标注 {src_xml}，跳过")
                continue

            # 复制图像
            dst_img = os.path.join(images_dir, split_name, f"{img_name}.jpg")
            shutil.copy(src_img, dst_img)

            # 转换标注
            dst_txt = os.path.join(labels_dir, split_name, f"{img_name}.txt")

            # 从 XML 的 <size> 读取图像宽高
            tree = ET.parse(src_xml)
            root = tree.getroot()
            size = root.find('size')
            w = int(size.find('width').text)
            h = int(size.find('height').text)
            convert_annotation(src_xml, dst_txt, w, h, classes)

    # 自动生成YOLO训练用yaml文件
    yaml_path = os.path.join(yolo_output, "voc.yaml")
    with open(yaml_path, "w", encoding="utf-8") as f:
        f.write(f"path: {yolo_output}\n")
        f.write("train: images/train\n")
        f.write("val: images/val\n")
        f.write("test: images/test\n")
        f.write("names:\n")
        for idx, cls in enumerate(classes):
            f.write(f"  {idx}: {cls}\n")
    print(f"\n✅ 生成训练配置文件：{yaml_path}")

    print(f"\n数据集转换完成！输出目录: {yolo_output}")

if __name__ == "__main__":
    # ==================== 配置区域 ====================
    # VOC2007数据集路径（你的真实路径）
    voc_path = r"C:\Users\方越\Desktop\智能设计与开发课堂代码\VOCtrainval_06-Nov-2007\VOCdevkit\VOC2007"
    # YOLO数据集输出路径
    yolo_output = r"C:\Users\方越\Desktop\智能设计与开发课堂代码\voc2yolo"

    # 数据集划分比例
    train_ratio = 0.7
    val_ratio = 0.15
    test_ratio = 0.15

    # VOC类别列表（顺序必须与索引对应）
    classes = [
        "aeroplane", "bicycle", "bird", "boat", "bottle",
        "bus", "car", "cat", "chair", "cow",
        "diningtable", "dog", "horse", "motorbike", "person",
        "pottedplant", "sheep", "sofa", "train", "tvmonitor"
    ]
    # ================================================

    prepare_yolo_dataset(yolo_output, voc_path, classes, train_ratio, val_ratio, test_ratio)
