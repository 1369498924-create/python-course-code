import numpy as np
import matplotlib.pyplot as plt
plt.rcParams['font.sans-serif'] = ['SimHei']
plt.rcParams['axes.unicode_minus'] = False
from sklearn.datasets import make_moons
from sklearn.model_selection import train_test_split
from sklearn.tree import DecisionTreeClassifier
from sklearn.metrics import accuracy_score
from sklearn.ensemble import RandomForestClassifier, BaggingClassifier
from sklearn.datasets import make_classification
from sklearn.ensemble import AdaBoostClassifier, RandomForestClassifier
from sklearn.metrics import classification_report
from sklearn.tree import DecisionTreeClassifier

X, y = make_moons(n_samples=1000, noise=0.3, random_state=42)
X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)
print(f"训练集: {X_train.shape} 测试集: {X_test.shape}")

plt.figure(figsize=(12, 5))
# 子图1：全部月牙数据
plt.subplot(1, 2, 1)
plt.scatter(X[:, 0], X[:, 1], c=y, cmap='bwr', s=30, edgecolors='k')
plt.title('全部数据 (月牙形状)')
plt.xlabel('特征 X1')
plt.ylabel('特征 X2')
plt.colorbar(label='类别 (0/1)')

# 子图2：训练集测试集划分
plt.subplot(1, 2, 2)
plt.scatter(X_train[:, 0], X_train[:, 1], c='blue', label='训练集', alpha=0.6, s=20)
plt.scatter(X_test[:, 0], X_test[:, 1], c='red', label='测试集', alpha=0.6, s=20)
plt.title('训练集 (蓝) 与 测试集 (红) 分布')
plt.xlabel('特征 X1')
plt.ylabel('特征 X2')
plt.legend()

plt.tight_layout()
plt.savefig('make_moons_fig.png', dpi=300, bbox_inches='tight')
plt.show()


dt_model = DecisionTreeClassifier(random_state=42)
dt_model.fit(X_train, y_train)
dt_acc = accuracy_score(y_test, dt_model.predict(X_test))
dt_train_acc = accuracy_score(y_train, dt_model.predict(X_train))
print(f"单决策树 训练准确率: {dt_train_acc:.4f} 测试准确率: {dt_acc:.4f}")
print(f"过拟合缺口 = {dt_train_acc - dt_acc:.4f}")





rf_model = RandomForestClassifier(n_estimators=100, max_features='sqrt', random_state=42)
rf_model.fit(X_train, y_train)
rf_acc = accuracy_score(y_test, rf_model.predict(X_test))
rf_train_acc = accuracy_score(y_train, rf_model.predict(X_train))
print(f"随机森林 训练准确率: {rf_train_acc:.4f} 测试准确率: {rf_acc:.4f}")

bag_model = BaggingClassifier(estimator=DecisionTreeClassifier(random_state=42),
                              n_estimators=100, random_state=42)
bag_model.fit(X_train, y_train)
bag_acc = accuracy_score(y_test, bag_model.predict(X_test))
print(f"纯Bagging(100棵)测试准确率: {bag_acc:.4f}")
for mf in [None, 'sqrt', 1, 2]:
    m = RandomForestClassifier(n_estimators=100, max_features=mf, random_state=42)
    m.fit(X_train, y_train)
    print(f"max_features={str(mf):>6}: 测试准确率={m.score(X_test, y_test):.4f}")
x1_min, x1_max = X[:, 0].min() - 0.5, X[:, 0].max() + 0.5
x2_min, x2_max = X[:, 1].min() - 0.5, X[:, 1].max() + 0.5
xx1, xx2 = np.meshgrid(np.linspace(x1_min, x1_max, 200),
                       np.linspace(x2_min, x2_max, 200))

def plot_decision_boundary(model, Xs, ys, ax, title):
    Z = model.predict(np.c_[xx1.ravel(), xx2.ravel()]).reshape(xx1.shape)
    ax.contourf(xx1, xx2, Z, alpha=0.8, cmap=plt.cm.Spectral)
    ax.scatter(Xs[:, 0], Xs[:, 1], c=ys, s=20, edgecolor='k', cmap=plt.cm.Spectral)
    ax.set_title(title)

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5))
plot_decision_boundary(dt_model, X_test, y_test, ax1, f'单决策树 (准确率: {dt_acc:.4f})')
plot_decision_boundary(rf_model, X_test, y_test, ax2, f'随机森林 (准确率: {rf_acc:.4f})')
plt.tight_layout()
plt.savefig("rf_vs_tree_boundary.png", dpi=110)
plt.close()
rf_oob = RandomForestClassifier(n_estimators=100, oob_score=True, random_state=42)
rf_oob.fit(X, y)
print(f"随机森林袋外分数(OOB): {rf_oob.oob_score_:.4f}")
n_range = [1, 5, 10, 20, 50, 100, 200, 300]
scores = []
for n in n_range:
    m = RandomForestClassifier(n_estimators=n, max_features='sqrt', random_state=42)
    m.fit(X_train, y_train)
    scores.append(m.score(X_test, y_test))
    print(f"n_estimators={n:>3} 测试准确率={scores[-1]:.4f}")

plt.figure(figsize=(9, 5))
plt.plot(n_range, scores, marker='o', linestyle='-', linewidth=2, markersize=8, color='royalblue')
plt.xlabel('随机森林中决策树数量 (n_estimators)', fontsize=12)
plt.ylabel('测试集准确率', fontsize=12)
plt.title('n_estimators 对随机森林性能的影响', fontsize=14)
plt.grid(True, linestyle='--', alpha=0.6)
plt.xscale('log')
plt.xticks(n_range, labels=[str(n) for n in n_range])
plt.ylim(0.85, 0.95)

for i, (n, acc) in enumerate(zip(n_range, scores)):
    plt.text(n, acc + 0.003, f'{acc:.3f}', ha='center', va='bottom', fontsize=9)

plt.savefig('rf_n_estimators.png', dpi=300, bbox_inches='tight')
print("\n图片已保存为 rf_n_estimators.png")
plt.show()
noise_list = [0.1, 0.2, 0.3, 0.4, 0.5]
scores_dt = []
scores_rf = []

for nz in noise_list:
    Xn, yn = make_moons(n_samples=1000, noise=nz, random_state=42)
    Xn_tr, Xn_te, yn_tr, yn_te = train_test_split(Xn, yn, test_size=0.2, random_state=42)
    dt = DecisionTreeClassifier(random_state=42).fit(Xn_tr, yn_tr)
    rf = RandomForestClassifier(n_estimators=100, max_features='sqrt', random_state=42).fit(Xn_tr, yn_tr)
    dt_score = dt.score(Xn_te, yn_te)
    rf_score = rf.score(Xn_te, yn_te)
    scores_dt.append(dt_score)
    scores_rf.append(rf_score)
    print(f"noise={nz}: 单树={dt_score:.4f} 随机森林={rf_score:.4f} 森林领先={rf_score-dt_score:+.4f}")

plt.figure(figsize=(8, 5))
plt.plot(noise_list, scores_dt, 'o-', label='决策树 (单棵)', linewidth=2, markersize=8)
plt.plot(noise_list, scores_rf, 's-', label='随机森林 (100棵)', linewidth=2, markersize=8)
plt.xlabel('噪声水平 (noise)')
plt.ylabel('测试准确率')
plt.title('不同噪声下决策树 vs 随机森林性能对比')
plt.legend()
plt.grid(True, linestyle='--', alpha=0.7)
plt.ylim(0.5, 1.0)
plt.savefig('rf_noise_sweep.png', dpi=300, bbox_inches='tight')
print("\n图片已保存为 rf_noise_sweep.png")
plt.show()


X, y = make_classification(n_samples=1000, n_features=20,
                           n_informative=15, n_redundant=5, random_state=42)
X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)
print(f"训练集: {X_train.shape} 测试集: {X_test.shape}")


ada_model = AdaBoostClassifier(n_estimators=50, learning_rate=1.0, random_state=42)
ada_model.fit(X_train, y_train)
print(f"AdaBoost 测试准确率: {ada_model.score(X_test, y_test):.4f}")

rf_model = RandomForestClassifier(n_estimators=50, random_state=42)
rf_model.fit(X_train, y_train)
print(f"随机森林 测试准确率: {rf_model.score(X_test, y_test):.4f}")

print("AdaBoost 分类报告：")
print(classification_report(y_test, ada_model.predict(X_test)))
print("随机森林 分类报告：")
print(classification_report(y_test, rf_model.predict(X_test)))
ada_small = AdaBoostClassifier(n_estimators=5, random_state=42).fit(X_train, y_train)
print(f"前5个基学习器的话语权 alpha = {np.round(ada_small.estimator_weights_, 3)}")

for depth in [1, 2, 3, 5]:
    m = AdaBoostClassifier(estimator=DecisionTreeClassifier(max_depth=depth),
                           n_estimators=100, random_state=42)
    m.fit(X_train, y_train)
    print(f"基学习器 max_depth={depth}: 训练={m.score(X_train, y_train):.4f} "
          f"测试={m.score(X_test, y_test):.4f}")
for lr in [0.1, 0.5, 1.0, 2.0]:
    a = AdaBoostClassifier(n_estimators=50, learning_rate=lr, random_state=42)
    b = AdaBoostClassifier(n_estimators=200, learning_rate=lr, random_state=42)
    a.fit(X_train, y_train)
    b.fit(X_train, y_train)
    print(f"lr={lr}: n=50 测试={a.score(X_test, y_test):.4f} | n=200 测试={b.score(X_test, y_test):.4f}")
