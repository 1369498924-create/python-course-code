# -*- coding: utf-8 -*-
"""PyTorch 设备选择、权重初始化、模型统计等工具（兼容 torch 2.x）。"""

import time
import math

import torch
import torch.nn as nn


def time_sync():
    """跨设备同步后的计时（CPU 直接返回时间，CUDA 先同步再计时）。"""
    if torch.cuda.is_available():
        torch.cuda.synchronize()
    return time.time()


def select_device(device='', batch_size=None):
    """选择训练/推理设备。device 例如 'cpu'、'0'、'0,1,2'。"""
    s = f'PyTorch {torch.__version__} '
    cpu = str(device).lower() == 'cpu'
    if cpu or not torch.cuda.is_available():
        device = torch.device('cpu')
        s += 'CPU'
    else:
        if device == '':
            device = '0'
        n = torch.cuda.device_count()
        ids = [int(x) for x in str(device).replace('cuda:', '').split(',') if x.strip()]
        if batch_size is not None and len(ids) > 1 and batch_size % len(ids) != 0:
            raise ValueError(f'batch-size {batch_size} 不能被 GPU 数 {len(ids)} 整除')
        device = torch.device(f'cuda:{ids[0]}')
        s += f'CUDA:{ids[0]} ({torch.cuda.get_device_name(0)})'
    print(s)
    return device


def initialize_weights(model):
    """常数初始化卷积/BN/偏置，等价于原仓库 initialize_weights。"""
    for m in model.modules():
        if isinstance(m, nn.Conv2d):
            pass
        elif isinstance(m, nn.BatchNorm2d):
            m.eps = 1e-3
            m.momentum = 0.03
        elif isinstance(m, (nn.LeakyReLU, nn.ReLU, nn.ReLU6)):
            m.inplace = True


def model_info(model, img_size=320):
    """打印模型层数、参数量与输入输出尺寸。"""
    n_p = sum(x.numel() for x in model.parameters())
    n_g = sum(x.numel() for x in model.parameters() if x.requires_grad)
    print(f'模型参数: {n_p:,} 个, 可训练: {n_g:,} 个, 输入尺寸: {img_size}')
    return n_p


def fuse_conv_and_bn(conv, bn):
    """推理时融合 Conv2d 与 BatchNorm2d（本实验可选，默认不启用）。"""
    fused = nn.Conv2d(conv.in_channels, conv.out_channels, conv.kernel_size,
                      stride=conv.stride, padding=conv.padding, groups=conv.groups, bias=True)
    w = conv.weight
    b = conv.bias if conv.bias is not None else torch.zeros(conv.out_channels, device=w.device)
    bn_w = bn.weight
    bn_b = bn.bias
    bn_rm = bn.running_mean
    bn_rv = bn.running_var
    sigma = (bn_rv + bn.eps).sqrt()
    fused.weight.data = (w * (bn_w / sigma).view(-1, 1, 1, 1))
    fused.bias.data = bn_b - bn_rm * bn_w / sigma + b / sigma * bn_w
    return fused
