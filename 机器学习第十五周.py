import numpy as np

# 1. HMM参数定义
Q = ["box1","box2","box3"]    # 状态集合
V = ["红","白"]                # 观测集合
O = [0, 1, 0]                  # 观测序列：0红，1白，[红，白，红]
A = np.array([[0.5,0.2,0.3],
              [0.3,0.5,0.2],
              [0.2,0.3,0.5]]) # 状态转移矩阵
B = np.array([[0.5,0.5],
              [0.4,0.6],
              [0.7,0.3]])     # 发射概率矩阵
pi = np.array([0.2,0.4,0.4])   # 初始状态概率

# 2. 前向算法
alpha = np.zeros((len(O), len(Q)))
# 初始化 t=0（第一个观测）
alpha[0] = pi * B[:, O[0]]
# 递推 t >= 1
for t in range(1, len(O)):
    # α_t = (α_{t-1} · A) ⊙ B[:, o_t]
    alpha[t] = alpha[t-1].dot(A) * B[:, O[t]]

# 序列总概率 = 最后时刻所有状态前向概率之和
prob = alpha[-1].sum()
print("各时刻前向概率矩阵 alpha：")
print(alpha)
print(f"\n观测序列【红，白，红】的概率 P(O|λ) = {prob:.6f}")
