# -*- coding: utf-8 -*-
"""
机器学习 实验六  概率图模型与强化学习算法实现与应用
------------------------------------------------------------
第一部分：基于 HMM 的天气—活动模型构建
第二部分：Viterbi 解码与状态预测
第三部分：CliffWalking-v1 环境探索
第四部分：Q-Learning 核心实现
第五部分：训练与学习曲线可视化
第六部分：折扣因子 γ 对比实验

依赖：pip install hmmlearn gymnasium matplotlib numpy
运行：直接运行本文件，控制台输出实验记录，图片同时保存到 ./实验六输出/
"""

import os
import numpy as np
import matplotlib.pyplot as plt
import warnings
from hmmlearn import hmm
import gymnasium as gym

warnings.filterwarnings('ignore')
plt.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei', 'Arial Unicode MS']
plt.rcParams['axes.unicode_minus'] = False

# 图片保存目录（与代码同级的“实验六输出”文件夹）
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '实验六输出')
os.makedirs(OUT_DIR, exist_ok=True)


def save(fig, name):
    path = os.path.join(OUT_DIR, name)
    fig.savefig(path, dpi=200, bbox_inches='tight')
    print(f'[图片已保存] {path}')


def title(text):
    print('\n' + '=' * 66)
    print(text)
    print('=' * 66)


# ==================================================================
# 第一部分：基于 HMM 的天气—活动模型构建
# ==================================================================
title('第一部分：基于 HMM 的天气—活动模型构建')

# 1. 定义状态与观测
states = ["Sunny", "Rainy"]
activities = ["walk", "shop", "clean"]

# 2. 设置 HMM 三组参数
start_prob = np.array([0.6, 0.4])
trans_prob = np.array([[0.7, 0.3], [0.4, 0.6]])
emission_prob = np.array([[0.6, 0.3, 0.1], [0.1, 0.4, 0.5]])

# 3. 创建模型并赋值
model = hmm.CategoricalHMM(n_components=2, n_features=3)
model.startprob_ = start_prob
model.transmat_ = trans_prob
model.emissionprob_ = emission_prob

print('隐藏状态集合：', states)
print('观测活动集合：', activities)
print('初始概率 π =', start_prob)
print('转移矩阵 A =\n', trans_prob)
print('发射矩阵 B =\n', emission_prob)
print('校验 发射矩阵每行之和 =', emission_prob.sum(axis=1),
      '，转移矩阵每行之和 =', trans_prob.sum(axis=1))

# ==================================================================
# 第二部分：Viterbi 解码与状态预测
# ==================================================================
title('第二部分：Viterbi 解码与状态预测')

# 4. 按 HMM 生成过程采样“天气—活动”序列
rng_hmm = np.random.default_rng(42)
T = 30
obs_seq = np.empty(T, dtype=int)
true_states = np.empty(T, dtype=int)
true_states[0] = rng_hmm.choice(2, p=start_prob)
obs_seq[0] = rng_hmm.choice(3, p=emission_prob[true_states[0]])
for t in range(1, T):
    true_states[t] = rng_hmm.choice(2, p=trans_prob[true_states[t - 1]])
    obs_seq[t] = rng_hmm.choice(3, p=emission_prob[true_states[t]])

obs_input = obs_seq.reshape(-1, 1)

print('30 天观测到的活动：')
print(' '.join(activities[i] for i in obs_seq))

# 5. 维特比解码：求最可能的天气序列
hidden_states = model.predict(obs_input)
log_prob, hidden_decode = model.decode(obs_input, lengths=[T], algorithm='viterbi')

print('\n真实天气序列      ：', ' '.join(states[i] for i in true_states))
print('predict 解码序列  ：', ' '.join(states[i] for i in hidden_states))
print('decode  解码序列  ：', ' '.join(states[i] for i in hidden_decode))
print('predict 与 decode 结果完全一致：',
      bool(np.array_equal(hidden_states, hidden_decode)))

print(f'\n解码准确率：{(hidden_states == true_states).mean():.4f}')
print(f'Viterbi 对数概率：{log_prob:.4f}')
print('最后一天解码天气：', states[hidden_states[-1]])
print('下一天天气概率：Sunny {:.4f}, Rainy {:.4f}'.format(
    model.transmat_[hidden_states[-1], 0], model.transmat_[hidden_states[-1], 1]))
print('=> 预测下一天最可能是：',
      states[int(np.argmax(model.transmat_[hidden_states[-1]]))])

# 补充：发射矩阵区分度对准确率的影响（对应“观察要点”）
print('\n[拓展] 发射矩阵区分度对解码准确率的影响：')
for tag, emi in [('原始（区分度高）', emission_prob),
                 ('中等区分度', np.array([[0.45, 0.35, 0.20], [0.25, 0.35, 0.40]])),
                 ('几乎不可区分', np.array([[0.34, 0.33, 0.33], [0.33, 0.33, 0.34]]))]:
    m2 = hmm.CategoricalHMM(n_components=2, n_features=3)
    m2.startprob_, m2.transmat_, m2.emissionprob_ = start_prob, trans_prob, emi
    print(f'    {tag:<10s} 解码准确率 = {(m2.predict(obs_input) == true_states).mean():.4f}')

# 图1：真实天气 vs 解码天气
fig1, ax = plt.subplots(figsize=(11, 3.2))
ax.step(np.arange(T), true_states, where='mid', linewidth=2.2, color='#2E86DE',
        label='真实天气（Sunny=0, Rainy=1）')
ax.step(np.arange(T), hidden_states + 0.05, where='mid', linewidth=1.6,
        linestyle='--', color='#E74C3C', label='Viterbi 解码天气')
ax.set_yticks([0, 1])
ax.set_yticklabels(['Sunny', 'Rainy'])
ax.set_xlabel('时间 t（天）')
ax.set_title(f'HMM 真实隐藏状态与 Viterbi 解码对比（准确率 '
             f'{(hidden_states == true_states).mean():.2%}）')
ax.legend(loc='center right', fontsize=9)
ax.grid(alpha=0.3)
plt.tight_layout()
save(fig1, '图1_HMM解码对比.png')

# ==================================================================
# 第三部分：CliffWalking-v1 环境探索
# ==================================================================
title('第三部分：CliffWalking-v1 环境探索')

env = gym.make('CliffWalking-v1')
print("状态空间：", env.observation_space)
print("动作空间：", env.action_space, "(0=向上, 1=向右, 2=向下, 3=向左)")
obs, info = env.reset(seed=42)
print("初始状态（左下角起点）：", obs)
for _ in range(5):
    action = env.action_space.sample()
    obs, reward, terminated, truncated, info = env.step(action)
    print(f"状态={obs}, 动作={action}, 即时奖励={reward}")
env.close()

# 补充：纯随机策略跑满 20 个回合，验证“随机极易掉进悬崖”
rand_returns, rand_steps, cliff_hits = [], [], 0
env = gym.make('CliffWalking-v1')
for ep in range(20):
    obs, info = env.reset(seed=100 + ep)
    total, steps, done = 0.0, 0, False
    while not done and steps < 200:
        obs, r, terminated, truncated, info = env.step(env.action_space.sample())
        total += r
        steps += 1
        done = terminated or truncated
        if r == -100:
            cliff_hits += 1
    rand_returns.append(total)
    rand_steps.append(steps)
env.close()
print(f"\n[补充] 纯随机策略 20 回合：平均累计奖励 = {np.mean(rand_returns):.1f}，"
      f"平均步数 = {np.mean(rand_steps):.1f}，掉崖次数 = {cliff_hits}")

# ==================================================================
# 第四部分：Q-Learning 核心实现
# ==================================================================
title('第四部分：Q-Learning 核心实现')

STATE_DIM = 48      # 悬崖寻路是 4x12 的网格
ACTION_DIM = 4      # 上下左右


def epsilon_greedy(Q, s, eps, rng):
    """ε-greedy：以概率 ε 随机探索，否则选择 Q 值最大的动作。"""
    if rng.random() < eps:
        return int(rng.integers(ACTION_DIM))
    return int(np.argmax(Q[s]))


def q_update(Q, s, a, r, s2, done, alpha=0.5, gamma=0.9):
    """Q(s,a) ← Q(s,a) + α [ r + γ·max Q(s',a') − Q(s,a) ]"""
    # 掉下悬崖或到达终点时 done=True，此时没有下一状态的价值
    target = r if done else r + gamma * np.max(Q[s2])
    Q[s, a] += alpha * (target - Q[s, a])


Q_demo = np.zeros((STATE_DIM, ACTION_DIM))
print('Q 表初始化：形状', Q_demo.shape, '，取值', Q_demo.min(), '~', Q_demo.max())

_rng = np.random.default_rng(0)
_qs, _qa, _qs2 = 36, 1, 37
print(f'演示一次更新：s={_qs}, a={_qa}（向右）, r=-1, s\'={_qs2}, done=False, α=0.5, γ=0.9')
q_update(Q_demo, _qs, _qa, -1.0, _qs2, False, 0.5, 0.9)
print(f'更新后 Q({_qs},{_qa}) = {Q_demo[_qs, _qa]:.4f}')
print('ε=1.0 随机探索 10 次选的动作：', [epsilon_greedy(Q_demo, 0, 1.0, _rng) for _ in range(10)])
print('ε=0.0 纯贪心选的动作：', epsilon_greedy(Q_demo, 0, 0.0, _rng))

# ==================================================================
# 第五部分：训练与学习曲线可视化
# ==================================================================
title('第五部分：训练与学习曲线可视化')


def train(gamma=0.9, episodes=500, alpha=0.5, seed=0):
    env = gym.make('CliffWalking-v1')
    rng = np.random.default_rng(seed)
    Q = np.zeros((STATE_DIM, ACTION_DIM))
    rList, jList = [], []
    eps = 1.0
    for i in range(episodes):
        obs, info = env.reset()
        s = obs
        rAll, done, steps = 0.0, False, 0
        while not done and steps < 200:      # 防止死循环
            a = epsilon_greedy(Q, s, eps, rng)
            obs2, r, terminated, truncated, info = env.step(a)
            done = terminated or truncated
            s2 = obs2
            q_update(Q, s, a, r, s2, done, alpha, gamma)
            rAll += r
            s = s2
            steps += 1
        rList.append(rAll)
        jList.append(steps)
        eps = max(0.05, eps * 0.99)
    env.close()
    return Q, rList, jList


def moving_average(x, window=20):
    return np.convolve(np.asarray(x, dtype=float), np.ones(window) / window, mode='valid')


def plot_learning_curve(rList, jList, title='', filename='图2_学习曲线.png'):
    fig, axes = plt.subplots(1, 2, figsize=(14, 5))
    axes[0].plot(rList, alpha=0.3, label='原始 reward', color='#4A90E2')
    axes[0].plot(np.arange(19, len(rList)), moving_average(rList, 20),
                 color='red', linewidth=2, label='20轮滑动平均')
    axes[0].set_xlabel('Episode')
    axes[0].set_ylabel('累计奖励')
    axes[0].set_title(f'学习曲线 (Reward) {title}')
    axes[0].legend()
    axes[0].grid(alpha=0.3)

    axes[1].plot(jList, alpha=0.3, color='green')
    axes[1].plot(np.arange(19, len(jList)), moving_average(jList, 20),
                 color='darkgreen', linewidth=2, label='20轮滑动平均')
    axes[1].set_xlabel('Episode')
    axes[1].set_ylabel('步数')
    axes[1].set_title(f'每轮步数 {title}')
    axes[1].legend()
    axes[1].grid(alpha=0.3)
    plt.tight_layout()
    save(fig, filename)


Q, rList, jList = train(gamma=0.9, episodes=500)
plot_learning_curve(rList, jList, title='(γ=0.9)', filename='图2_学习曲线_gamma0.9.png')

print(f'前 50 轮平均奖励：{np.mean(rList[:50]):.2f}')
print(f'末 50 轮平均奖励：{np.mean(rList[-50:]):.2f}')
print(f'末 50 轮平均步数：{np.mean(jList[-50:]):.2f} (最优路径为 13 步)')
print(f'训练过程中触发悬崖惩罚（单轮奖励 ≤ -100）的回合数：'
      f'{sum(1 for r in rList if r <= -100)}')

# 测试纯贪心策略的最优路径长度
env = gym.make('CliffWalking-v1')
obs, info = env.reset(seed=99)
s = obs
steps = 0
path = [s]
done = False
while not done and steps < 100:
    a = int(np.argmax(Q[s]))
    obs, r, terminated, truncated, info = env.step(a)
    done = terminated or truncated
    s = obs
    path.append(s)
    steps += 1
env.close()
reached = (s == 47)
print('贪心策略测试：从起点 36 到终点 47 走了', steps, '步。',
      '已到达终点' if reached else '未到达终点（原地打转，步数用尽）')
print('路径状态序列：', path)

# 图3：网格与贪心路径
fig3, ax = plt.subplots(figsize=(11, 4.0))
nrow, ncol = 4, 12
for rr in range(nrow):
    for cc in range(ncol):
        st = rr * ncol + cc
        if rr == 3 and 1 <= cc <= 10:
            face = '#F5B7B1'
        elif st == 36:
            face = '#ABEBC6'
        elif st == 47:
            face = '#F9E79F'
        else:
            face = '#FBFCFC'
        ax.add_patch(plt.Rectangle((cc, nrow - 1 - rr), 1, 1, facecolor=face,
                                   edgecolor='#95A5A6', linewidth=1.0))
        ax.text(cc + 0.5, nrow - 1 - rr + 0.5, str(st), ha='center', va='center',
                fontsize=7, color='#566573')
for cc in range(1, 11):
    ax.text(cc + 0.5, 0.5, '悬崖', ha='center', va='center', fontsize=9, color='#C0392B')
ax.text(0.5, 0.5, '起点', ha='center', va='center', fontsize=9, color='#1E8449')
ax.text(11.5, 0.5, '终点', ha='center', va='center', fontsize=9, color='#B7950B')
xs = [(st % ncol) + 0.5 for st in path]
ys = [(nrow - 1 - st // ncol) + 0.5 for st in path]
ax.plot(xs, ys, color='#2E86DE', linewidth=2.6, marker='o', markersize=5, zorder=5)
ax.annotate('', xy=(xs[-1], ys[-1]), xytext=(xs[-2], ys[-2]),
            arrowprops=dict(arrowstyle='->', color='#E74C3C', linewidth=2.4), zorder=6)
ax.set_xlim(0, ncol)
ax.set_ylim(0, nrow)
ax.set_aspect('equal')
ax.axis('off')
ax.set_title(f'Q-Learning 贪心策略学到的路径（γ=0.9），共 {len(path) - 1} 步，理论最优 13 步')
plt.tight_layout()
save(fig3, '图3_最优路径.png')

# 图4：Q 表热力图
fig4, ax = plt.subplots(figsize=(12, 3.0))
vmax = np.abs(Q).max()
im = ax.imshow(Q.T, cmap='RdYlGn', aspect='auto', vmin=-vmax, vmax=vmax)
ax.set_yticks(range(4))
ax.set_yticklabels(['上', '右', '下', '左'])
ax.set_xticks(range(0, 48, 2))
ax.set_xticklabels(range(0, 48, 2), fontsize=7)
ax.set_xlabel('状态编号（0-11 第1行 … 36-47 第4行）')
ax.set_title('训练后 Q 表热力图（γ=0.9，500 episodes）：每个状态下四个动作的价值')
plt.colorbar(im, ax=ax, label='Q 值')
plt.tight_layout()
save(fig4, '图4_Q表热力图.png')

# ==================================================================
# 第六部分：折扣因子 γ 对比实验
# ==================================================================
title('第六部分：折扣因子 γ 对比实验')

gammas = [0.0, 0.5, 0.9, 0.99]
results, curves, steps_curves, greedy = [], {}, {}, {}

for g in gammas:
    Q_g, r_g, j_g = train(gamma=g, episodes=500, seed=0)
    curves[g], steps_curves[g] = r_g, j_g
    last50_r, last50_j = np.mean(r_g[-50:]), np.mean(j_g[-50:])
    results.append((g, last50_r, last50_j))

    # 该 γ 下纯贪心策略的实际表现
    env = gym.make('CliffWalking-v1')
    obs, info = env.reset(seed=99)
    s, st, done, fall = obs, 0, False, False
    while not done and st < 100:
        obs, r, terminated, truncated, info = env.step(int(np.argmax(Q_g[s])))
        done = terminated or truncated
        s = obs
        st += 1
        if r == -100:
            fall = True
    env.close()
    if fall:
        state_txt = '掉入悬崖'
    elif s == 47:
        state_txt = '到达终点'
    else:
        state_txt = '未到终点，原地打转'
    greedy[g] = (st, state_txt)
    print(f'γ={g:<5.2f} 末50轮平均奖励={last50_r:7.2f} 末50轮平均步数={last50_j:5.1f} '
          f'| 贪心测试 {st} 步，{state_txt}')

colors = ['#C0392B', '#E67E22', '#27AE60', '#2E86DE']

fig5 = plt.figure(figsize=(10, 5))
for g, c in zip(gammas, colors):
    plt.plot(moving_average(curves[g], 20), label=f'γ={g}', color=c, linewidth=1.9)
plt.xlabel('Episode')
plt.ylabel('累计奖励（20轮滑动平均）')
plt.title('不同折扣因子 γ 下的学习曲线对比 (CliffWalking)')
plt.legend()
plt.grid(alpha=0.3)
plt.tight_layout()
save(fig5, '图5_折扣因子γ学习曲线对比.png')

fig6 = plt.figure(figsize=(10, 5))
for g, c in zip(gammas, colors):
    plt.plot(moving_average(steps_curves[g], 20), label=f'γ={g}', color=c, linewidth=1.9)
plt.xlabel('Episode')
plt.ylabel('每轮步数（20轮滑动平均）')
plt.title('不同折扣因子 γ 下的每轮步数对比 (CliffWalking)')
plt.legend()
plt.grid(alpha=0.3)
plt.tight_layout()
save(fig6, '图6_折扣因子γ步数对比.png')

print('\n折扣因子对比表：')
print(f"{'γ':>6} | {'末50轮平均奖励':>14} | {'末50轮平均步数':>14} | {'贪心测试步数':>12} | 贪心测试结果")
print('-' * 78)
for g, lr, lj in results:
    print(f'{g:>6.2f} | {lr:>14.2f} | {lj:>14.1f} | {greedy[g][0]:>12d} | {greedy[g][1]}')

title('实验关键结果汇总')
print(f'HMM 解码准确率                     : {(hidden_states == true_states).mean():.4f}')
print(f'HMM Viterbi 对数概率               : {log_prob:.4f}')
print(f'Q-learning(γ=0.9) 末50轮平均奖励   : {np.mean(rList[-50:]):.2f}')
print(f'Q-learning(γ=0.9) 末50轮平均步数   : {np.mean(jList[-50:]):.2f}')
print(f'贪心策略实际步数                   : {steps}（理论最优 13）')
print(f'\n全部图片保存在：{OUT_DIR}')

plt.show()
