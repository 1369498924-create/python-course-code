# -*- coding: utf-8 -*-
"""
机器学习 第十三周 实验五：半监督学习算法实现与应用实验
数据集：sklearn 手写数字数据集 load_digits（1797 个样本，64 维特征，10 类）
主要内容：
    准备工作   —— 导入库、加载数据、7:3 分层划分
    第一部分   —— 数据准备与监督学习基线（仅用标记数据）
    第二部分   —— 自训练 Self-Training（置信度阈值 + 伪标签迭代）
    第三部分   —— 标签传播 LabelPropagation / 标签扩散 LabelSpreading
    第四部分   —— 不同标记比例（5%/10%/20%/30%/50%）的影响分析
    第五部分   —— 综合对比可视化（折线图 + 柱状图 + 混淆矩阵）
说明：所有图片保存在脚本同目录的「实验五输出」文件夹中，所有数值同时写入 运行结果.txt
"""

import os
import numpy as np
import matplotlib
import matplotlib.pyplot as plt
from sklearn.datasets import load_digits
from sklearn.model_selection import train_test_split
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, classification_report
from sklearn.semi_supervised import (SelfTrainingClassifier,
                                     LabelPropagation,
                                     LabelSpreading)

# ---------- 0. 基础设置 ----------
plt.rcParams['font.sans-serif'] = ['SimHei']   # 正常显示中文标签
plt.rcParams['axes.unicode_minus'] = False     # 正常显示负号
plt.rcParams['figure.dpi'] = 120

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '实验五输出')
os.makedirs(OUT_DIR, exist_ok=True)

# 同时把控制台输出写入日志文件，方便写实验报告
LOG_PATH = os.path.join(OUT_DIR, '运行结果.txt')
_log_file = open(LOG_PATH, 'w', encoding='utf-8')


def log(*args):
    """打印到控制台，同时写入运行结果.txt"""
    text = ' '.join(str(a) for a in args)
    print(text)
    _log_file.write(text + '\n')


def show(fig_name):
    """保存图片到输出目录"""
    path = os.path.join(OUT_DIR, fig_name)
    plt.savefig(path, bbox_inches='tight')
    log(f'[图片已保存] {path}')


# ---------- 准备工作：导入库与加载数据 ----------
digits = load_digits()
X, y = digits.data, digits.target
X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.3, random_state=42, stratify=y
)

log('=' * 60)
log('数据集信息')
log('=' * 60)
log(f'样本总数：{X.shape[0]}，特征数：{X.shape[1]}，类别数：{len(np.unique(y))}')
log(f'训练集：{X_train.shape[0]}，测试集：{X_test.shape[0]}')

# 看一眼原始手写数字长什么样（前 20 张）
fig, axes = plt.subplots(2, 10, figsize=(10, 2.6))
for i, ax in enumerate(axes.ravel()):
    ax.imshow(digits.images[i], cmap='gray_r')
    ax.set_title(str(digits.target[i]), fontsize=9)
    ax.axis('off')
fig.suptitle('手写数字数据集样例（前 20 张）', fontsize=12)
show('fig0_数据样例.png')
plt.close(fig)


# ---------- 第一部分：数据准备与监督学习基线 ----------
def mark_unlabeled(y, labeled_ratio, seed=42):
    """
    按类别随机保留 labeled_ratio 比例的标签，其余标签置为 -1
    -1 是 Scikit-learn 约定的「未标记」标记
    """
    rng = np.random.RandomState(seed)
    y_semi = np.full(y.shape, -1, dtype=int)
    for c in np.unique(y):
        idx = np.where(y == c)[0]          # 取出该类的所有样本下标
        rng.shuffle(idx)                  # 打乱顺序，随机挑选
        n_labeled = max(1, int(len(idx) * labeled_ratio))  # 每类至少留 1 个
        y_semi[idx[:n_labeled]] = c       # 前 n_labeled 个保留真实标签
    return y_semi


log('')
log('=' * 60)
log('第一部分：数据准备与监督学习基线')
log('=' * 60)

y_semi = mark_unlabeled(y_train, labeled_ratio=0.1)
labeled_mask = (y_semi != -1)
log(f'标记样本数：{labeled_mask.sum()}，未标记样本数：{(~labeled_mask).sum()}')

base_clf = LogisticRegression(max_iter=5000, random_state=42)
base_clf.fit(X_train[labeled_mask], y_semi[labeled_mask])
acc_base = accuracy_score(y_test, base_clf.predict(X_test))
log(f'仅用10%标记数据的基线准确率：{acc_base:.4f}')

# 作为额外对照：如果 100% 标签都可用，逻辑回归能到多少
full_clf = LogisticRegression(max_iter=5000, random_state=42)
full_clf.fit(X_train, y_train)
acc_full = accuracy_score(y_test, full_clf.predict(X_test))
log(f'参考值：使用100%标记数据的逻辑回归准确率：{acc_full:.4f}')


# ---------- 第二部分：自训练 Self-Training ----------
log('')
log('=' * 60)
log('第二部分：自训练（Self-Training）')
log('=' * 60)

st = SelfTrainingClassifier(
    estimator=LogisticRegression(max_iter=5000, random_state=42),
    threshold=0.8,
    max_iter=50,
    verbose=False
)
st.fit(X_train, y_semi)
acc_st = accuracy_score(y_test, st.predict(X_test))
log(f'自训练准确率：{acc_st:.4f}，提升：{acc_st - acc_base:+.4f}')
log(f'实际迭代轮数：{st.n_iter_}')

# 阈值扫描：观察置信度阈值对性能的影响
thresholds = [0.6, 0.7, 0.8, 0.9]
st_accs, st_iters = [], []
log('')
log('阈值扫描（自训练）：')
for th in thresholds:
    model = SelfTrainingClassifier(
        estimator=LogisticRegression(max_iter=5000, random_state=42),
        threshold=th, max_iter=50
    ).fit(X_train, y_semi)
    acc = accuracy_score(y_test, model.predict(X_test))
    st_accs.append(acc)
    st_iters.append(model.n_iter_)
    log(f'  threshold={th:.1f} -> 准确率={acc:.4f}，迭代轮数={model.n_iter_}')

fig, ax1 = plt.subplots(figsize=(7, 4.2))
ax1.plot(thresholds, st_accs, 'o-', color='#d62728', label='自训练准确率')
ax1.axhline(acc_base, ls='--', color='gray', label=f'基线 {acc_base:.4f}')
ax1.set_xlabel('置信度阈值 threshold')
ax1.set_ylabel('测试集准确率')
ax1.set_title('自训练：不同置信度阈值下的准确率')
ax1.grid(True, alpha=0.3)
ax1.legend(loc='lower right')
for x, a in zip(thresholds, st_accs):
    ax1.annotate(f'{a:.4f}', (x, a), textcoords='offset points', xytext=(0, 8),
                 ha='center', fontsize=8)
show('fig1_自训练阈值扫描.png')
plt.close(fig)


# ---------- 第三部分：标签传播与标签扩散 ----------
log('')
log('=' * 60)
log('第三部分：标签传播（Label Propagation）与标签扩散（Label Spreading）')
log('=' * 60)

# 3.1 先按指导书给定参数（rbf, gamma=15）运行，观察结果
lp = LabelPropagation(kernel='rbf', gamma=15, max_iter=1000)
lp.fit(X_train, y_semi)
acc_lp_guide = accuracy_score(y_test, lp.predict(X_test))
log(f'按指导书参数（rbf, gamma=15）标签传播准确率：{acc_lp_guide:.4f}')

ls = LabelSpreading(kernel='rbf', gamma=15, alpha=0.2, max_iter=100)
ls.fit(X_train, y_semi)
acc_ls_guide = accuracy_score(y_test, ls.predict(X_test))
log(f'按指导书参数（rbf, gamma=15）标签扩散准确率：{acc_ls_guide:.4f}')

# 3.2 原因排查：64 维特征下 gamma=15 使 exp(-gamma*d^2) 全部下溢为 0，
#     相似度矩阵退化成全零，归一化时出现 0/0，传播结果全部塌缩到同一类
sq_dist = ((X_train[:, None, :] - X_train[None, :, :]) ** 2).sum(-1)
log(f'平均样本间平方距离约为 {sq_dist.mean():.1f}，gamma*d^2 ≈ {15 * sq_dist.mean():.0f}')
log(f'rbf 相似度矩阵非零元素占比：{(np.exp(-15 * sq_dist) > 1e-12).mean():.2%}')
log('说明：gamma=15 在 64 维原始像素特征上过大，核值几乎全部下溢为 0，图结构失效。')

# 3.3 参数扫描：寻找合理的核宽度（gamma）与近邻数（knn）
gammas = [0.01, 0.05, 0.1, 0.2, 1, 5, 15, 20, 50]
lp_gamma_accs, ls_gamma_accs = [], []
log('')
log('gamma 扫描（标签传播 / 标签扩散）：')
for g in gammas:
    a1 = accuracy_score(y_test, LabelPropagation(kernel='rbf', gamma=g,
                                                 max_iter=1000)
                        .fit(X_train, y_semi).predict(X_test))
    a2 = accuracy_score(y_test, LabelSpreading(kernel='rbf', gamma=g, alpha=0.2,
                                               max_iter=100)
                        .fit(X_train, y_semi).predict(X_test))
    lp_gamma_accs.append(a1)
    ls_gamma_accs.append(a2)
    log(f'  gamma={g:>5} -> 标签传播={a1:.4f}，标签扩散={a2:.4f}')

ks = [3, 5, 7, 10, 15]
lp_knn_accs = []
log('knn 核扫描：')
for k in ks:
    a = accuracy_score(y_test, LabelPropagation(kernel='knn', n_neighbors=k,
                                               max_iter=1000)
                       .fit(X_train, y_semi).predict(X_test))
    lp_knn_accs.append(a)
    log(f'  n_neighbors={k:>2} -> 标签传播={a:.4f}')

# 3.4 采用修正后的参数（rbf, gamma=0.01）重新完成标签传播与标签扩散
GAMMA = 0.01
lp = LabelPropagation(kernel='rbf', gamma=GAMMA, max_iter=1000)
lp.fit(X_train, y_semi)
acc_lp = accuracy_score(y_test, lp.predict(X_test))
log('')
log(f'标签传播（rbf, gamma={GAMMA}）准确率：{acc_lp:.4f}，提升：{acc_lp - acc_base:+.4f}')

ls = LabelSpreading(kernel='rbf', gamma=GAMMA, alpha=0.2, max_iter=100)
ls.fit(X_train, y_semi)
acc_ls = accuracy_score(y_test, ls.predict(X_test))
log(f'标签扩散（rbf, gamma={GAMMA}, alpha=0.2）准确率：{acc_ls:.4f}，提升：{acc_ls - acc_base:+.4f}')

# 核参数对比图（对数横轴更直观）
fig, ax = plt.subplots(figsize=(7.5, 4.2))
ax.semilogx(gammas, lp_gamma_accs, 'o-', label='LabelPropagation')
ax.semilogx(gammas, ls_gamma_accs, 's-', label='LabelSpreading')
ax.axhline(acc_base, ls='--', color='gray', label=f'基线 {acc_base:.4f}')
ax.set_xlabel('核宽度 gamma（对数坐标）')
ax.set_ylabel('测试集准确率')
ax.set_title('图半监督方法：不同 gamma 下的准确率')
ax.grid(True, alpha=0.3, which='both')
ax.legend()
show('fig2_gamma扫描.png')
plt.close(fig)

fig, ax = plt.subplots(figsize=(7, 4))
ax.plot(ks, lp_knn_accs, 'o-', color='#9467bd')
ax.axhline(acc_base, ls='--', color='gray', label=f'基线 {acc_base:.4f}')
ax.set_xlabel('近邻数 n_neighbors')
ax.set_ylabel('测试集准确率')
ax.set_title('knn 核：不同近邻数下的标签传播准确率')
ax.grid(True, alpha=0.3)
ax.legend()
show('fig2b_knn核扫描.png')
plt.close(fig)


# ---------- 第四部分：不同标记数据比例的影响 ----------
log('')
log('=' * 60)
log('第四部分：不同标记数据比例的影响分析')
log('=' * 60)

ratios = [0.05, 0.1, 0.2, 0.3, 0.5]
results = {'基线(仅标记)': [], '自训练': [], '标签传播': [], '标签扩散': []}

for r in ratios:
    ys = mark_unlabeled(y_train, labeled_ratio=r)
    m = (ys != -1)

    # 基线：只用标记数据训练逻辑回归
    b = LogisticRegression(max_iter=5000, random_state=42).fit(X_train[m], ys[m])
    results['基线(仅标记)'].append(accuracy_score(y_test, b.predict(X_test)))

    # 自训练
    s = SelfTrainingClassifier(
        LogisticRegression(max_iter=5000, random_state=42), threshold=0.8, max_iter=50
    ).fit(X_train, ys)
    results['自训练'].append(accuracy_score(y_test, s.predict(X_test)))

    # 标签传播（使用排查后确定的 gamma=0.01）
    g = LabelPropagation(kernel='rbf', gamma=GAMMA, max_iter=1000).fit(X_train, ys)
    results['标签传播'].append(accuracy_score(y_test, g.predict(X_test)))

    # 标签扩散
    d = LabelSpreading(kernel='rbf', gamma=GAMMA, alpha=0.2, max_iter=100).fit(X_train, ys)
    results['标签扩散'].append(accuracy_score(y_test, d.predict(X_test)))

    log(f'标记比例 {r:.0%}：标记样本 {m.sum()} 个')
    for name in results:
        log(f'    {name}: {results[name][-1]:.4f}')

log('')
log('汇总（行=方法，列=标记比例 5%/10%/20%/30%/50%）：')
for name, accs in results.items():
    log(f'{name}: ' + ' '.join(f'{a:.4f}' for a in accs))


# ---------- 第五部分：综合对比可视化 ----------
log('')
log('=' * 60)
log('第五部分：综合对比可视化')
log('=' * 60)

# 5.1 性能曲线：准确率随标记比例变化
fig, ax = plt.subplots(figsize=(8.5, 5))
markers = {'基线(仅标记)': 'o', '自训练': 's', '标签传播': '^', '标签扩散': 'D'}
colors = {'基线(仅标记)': '#7f7f7f', '自训练': '#d62728',
          '标签传播': '#1f77b4', '标签扩散': '#2ca02c'}
for name, accs in results.items():
    ax.plot(ratios, accs, marker=markers[name], color=colors[name], label=name)
ax.set_xlabel('标记数据比例')
ax.set_ylabel('测试集准确率')
ax.set_title('不同标记数据比例下的性能对比')
ax.set_xticks(ratios)
ax.set_xticklabels([f'{r:.0%}' for r in ratios])
ax.grid(True, alpha=0.3)
ax.legend()
show('fig3_标记比例性能曲线.png')
plt.close(fig)

# 5.2 柱状图：10% 标记比例下四种方法对比
labels = ratio_list = [f'{r:.0%}' for r in ratios]
x_idx = 1   # ratios[1] == 10%
fig, ax = plt.subplots(figsize=(7.5, 4.6))
names = list(results.keys())
vals = [results[n][x_idx] for n in names]
bars = ax.bar(names, vals, color=[colors[n] for n in names], width=0.55)
ax.axhline(acc_base, ls='--', color='black', lw=1, label='基线参考线')
ax.set_ylabel('测试集准确率')
ax.set_title('标记比例 10% 时各方法准确率对比')
ax.set_ylim(0, 1.02)
ax.grid(True, axis='y', alpha=0.3)
for b, v in zip(bars, vals):
    ax.annotate(f'{v:.4f}', (b.get_x() + b.get_width() / 2, v),
                textcoords='offset points', xytext=(0, 4), ha='center', fontsize=9)
ax.legend()
show('fig4_10%柱状图.png')
plt.close(fig)

# 5.3 提升幅度柱状图：相对 10% 基线的增益
fig, ax = plt.subplots(figsize=(7.5, 4.2))
gains = [results[n][x_idx] - results['基线(仅标记)'][x_idx]
         for n in ['自训练', '标签传播', '标签扩散']]
bars = ax.bar(['自训练', '标签传播', '标签扩散'], gains,
              color=['#d62728', '#1f77b4', '#2ca02c'], width=0.5)
ax.axhline(0, color='black', lw=1)
ax.set_ylabel('相对基线的准确率提升')
ax.set_title('标记比例 10% 时半监督方法带来的性能提升')
for b, g in zip(bars, gains):
    ax.annotate(f'{g:+.4f}', (b.get_x() + b.get_width() / 2, g),
                textcoords='offset points', xytext=(0, 4 if g >= 0 else -12),
                ha='center', fontsize=9)
ax.grid(True, axis='y', alpha=0.3)
show('fig5_提升幅度图.png')
plt.close(fig)

# 5.4 混淆矩阵：对比基线与最优半监督方法（10% 标记比例）
ys10 = mark_unlabeled(y_train, labeled_ratio=0.1)
m10 = (ys10 != -1)
base10 = LogisticRegression(max_iter=5000, random_state=42).fit(X_train[m10], ys10[m10])
lp10 = LabelPropagation(kernel='rbf', gamma=GAMMA, max_iter=1000).fit(X_train, ys10)

fig, axes = plt.subplots(1, 2, figsize=(11, 4.8))
for ax, (title, pred) in zip(axes, [
    ('基线（仅10%标记数据）', base10.predict(X_test)),
    ('标签传播（10%标记 + 全部未标记）', lp10.predict(X_test))
]):
    cm = confusion_matrix(y_test, pred)
    im = ax.imshow(cm, cmap='Blues')
    ax.set_title(title, fontsize=11)
    ax.set_xlabel('预测类别')
    ax.set_ylabel('真实类别')
    for i in range(10):
        for j in range(10):
            ax.text(j, i, cm[i, j], ha='center', va='center', fontsize=7,
                    color='white' if cm[i, j] > cm.max() / 2 else 'black')
plt.colorbar(im, ax=axes, shrink=0.8)
show('fig6_混淆矩阵对比.png')
plt.close(fig)

log('')
log('分类报告（标签传播，标记比例 10%）：')
log(classification_report(y_test, lp10.predict(X_test), digits=3))

# 5.5 10% 标记比例下未标记样本的伪标签情况（自训练最终接纳情况）
log('')
log('=' * 60)
log('实验结论数据（标记比例 5% → 50%）')
log('=' * 60)
for name, accs in results.items():
    start, end = accs[0], accs[-1]
    log(f'{name}: {start:.4f} → {end:.4f}（提升 {end - start:+.4f}）')
log(f'10% 标记比例下，标签传播相对基线提升 {results["标签传播"][1] - results["基线(仅标记)"][1]:+.4f}')
log(f'10% 标记比例下，自训练相对基线提升 {results["自训练"][1] - results["基线(仅标记)"][1]:+.4f}')
log('')
log(f'全部输出已保存到：{OUT_DIR}')
_log_file.close()
