import numpy as np
import matplotlib.pyplot as plt
from sklearn.datasets import load_digits
from sklearn.model_selection import train_test_split
from sklearn.svm import SVC
from sklearn.calibration import CalibratedClassifierCV
from sklearn.semi_supervised import SelfTrainingClassifier
from sklearn.metrics import accuracy_score
import warnings
warnings.filterwarnings("ignore") # 可选，屏蔽剩余次要警告

# ---------------------- 自定义 mark_unlabeled 函数 ----------------------
def mark_unlabeled(y, labeled_ratio=0.1, random_state=42):
    rng = np.random.RandomState(random_state)
    y_masked = y.copy()
    n_samples = len(y_masked)
    indices = rng.permutation(n_samples)
    n_labeled = int(n_samples * labeled_ratio)
    unlabeled_idx = indices[n_labeled:]
    y_masked[unlabeled_idx] = -1
    return y_masked

# ===================== 加载数据、划分 7:3 训练/测试集 =====================
digits = load_digits()
X, y = digits.data, digits.target
X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.3, stratify=y, random_state=42
)
y_train_masked = mark_unlabeled(y_train, labeled_ratio=0.1, random_state=42)

# ===================== 任务一：基线模型 =====================
mask = y_train_masked != -1
X_labeled = X_train[mask]
y_labeled = y_train_masked[mask]

base_svm = SVC(kernel="rbf", random_state=42)
base_cal = CalibratedClassifierCV(base_svm, ensemble=False)
base_cal.fit(X_labeled, y_labeled)
y_pred_baseline = base_cal.predict(X_test)
acc_baseline = accuracy_score(y_test, y_pred_baseline)
print(f"【任务一 基线准确率】：{acc_baseline:.4f}")

# ===================== 任务二：自训练SVM，threshold=0.8 =====================
svm_base = SVC(kernel="rbf", random_state=42)
cal_svm = CalibratedClassifierCV(svm_base, ensemble=False)
self_train_clf = SelfTrainingClassifier(
    cal_svm, threshold=0.8, max_iter=10, verbose=False
)
self_train_clf.fit(X_train, y_train_masked)
y_pred_self = self_train_clf.predict(X_test)
acc_self = accuracy_score(y_test, y_pred_self)
improve = acc_self - acc_baseline
iter_actual = self_train_clf.n_iter_
print(f"【任务二 threshold=0.8】 准确率：{acc_self:.4f}，相比基线提升：{improve:.4f}，实际迭代轮数：{iter_actual}")

# ===================== 任务三：遍历阈值 =====================
threshold_list = [0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95]
acc_list = []
iter_list = []

for th in threshold_list:
    svm_t = SVC(kernel="rbf", random_state=42)
    cal_t = CalibratedClassifierCV(svm_t, ensemble=False)
    st_clf = SelfTrainingClassifier(cal_t, threshold=th, max_iter=10, verbose=False)
    st_clf.fit(X_train, y_train_masked)
    pred = st_clf.predict(X_test)
    acc = accuracy_score(y_test, pred)
    acc_list.append(acc)
    iter_list.append(st_clf.n_iter_)
    print(f"阈值={th}, 准确率={acc:.4f}, 迭代轮数={st_clf.n_iter_}")

# ---------------------- 绘制阈值-准确率折线图 ----------------------
plt.rcParams["font.sans-serif"] = ["SimHei"]
plt.figure(figsize=(8, 5))
plt.plot(threshold_list, acc_list, marker="o", linewidth=2, label="自训练准确率")
plt.axhline(y=acc_baseline, color="r", linestyle="--", label=f"基线准确率 {acc_baseline:.4f}")
plt.xlabel("阈值 threshold")
plt.ylabel("测试集准确率")
plt.title("阈值对自训练SVM准确率的影响")
plt.grid(alpha=0.3)
plt.legend()
plt.show()

# 阈值-迭代次数图
plt.figure(figsize=(8,5))
plt.plot(threshold_list, iter_list, marker="s", c="green", linewidth=2)
plt.xlabel("阈值 threshold")
plt.ylabel("实际迭代轮数")
plt.title("阈值与自训练迭代轮数关系")
plt.grid(alpha=0.3)
plt.show()
