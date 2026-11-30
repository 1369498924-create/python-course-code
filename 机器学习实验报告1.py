import numpy as np
import matplotlib.pyplot as plt
from sklearn.datasets import load_breast_cancer
from sklearn.model_selection import train_test_split, cross_val_score
from sklearn.tree import DecisionTreeClassifier
from sklearn.ensemble import BaggingClassifier, AdaBoostClassifier, RandomForestClassifier
from sklearn.metrics import accuracy_score
from xgboost import XGBClassifier
from lightgbm import LGBMClassifier

# 解决中文显示
plt.rcParams['font.sans-serif'] = ['SimHei']
plt.rcParams['axes.unicode_minus'] = False

# ====================== 数据加载与划分 ======================
cancer = load_breast_cancer()
X, y = cancer.data, cancer.target
X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.3, random_state=42, stratify=y
)

print("=" * 60)
print("数据集信息")
print("=" * 60)
print(f"样本总数：{X.shape[0]}，特征数：{X.shape[1]}，类别数：{len(np.unique(y))}")
print(f"训练集：{X_train.shape[0]}，测试集：{X_test.shape[0]}")
print(f"类别标签：0-恶性，1-良性")
print(f"\n特征名称（前10个）：")
for i, name in enumerate(cancer.feature_names[:10]):
    print(f"  {i}: {name}")

# 超参列表
n_estimators_list = [10, 50, 100, 200]

# ====================== 1. 单棵决策树（基线） ======================
dt = DecisionTreeClassifier(random_state=42)
dt.fit(X_train, y_train)
y_pred_dt = dt.predict(X_test)
acc_dt = accuracy_score(y_test, y_pred_dt)
print("\n" + "="*60)
print("【1. 单棵决策树基线模型】")
print(f"单棵决策树测试集准确率：{acc_dt:.4f}")

# ====================== 2. Bagging 实验 ======================
print("\n" + "="*60)
print("【2. Bagging 集成模型】")
bagging_scores = []
for n in n_estimators_list:
    bagging = BaggingClassifier(
        estimator=DecisionTreeClassifier(random_state=42),
        n_estimators=n,
        random_state=42
        # n_jobs=-1 删掉，避免中文路径多进程报错
    )
    bagging.fit(X_train, y_train)
    y_pred = bagging.predict(X_test)
    acc = accuracy_score(y_test, y_pred)
    bagging_scores.append(acc)
    print(f"n_estimators={n:3d}，测试集准确率：{acc:.4f}")

# ====================== 3. AdaBoost 实验 ======================
print("\n" + "="*60)
print("【3. AdaBoost 集成模型】")
adaboost_scores = []
for n in n_estimators_list:
    adaboost = AdaBoostClassifier(
        estimator=DecisionTreeClassifier(max_depth=1, random_state=42),
        n_estimators=n,
        learning_rate=1.0,
        random_state=42
    )
    adaboost.fit(X_train, y_train)
    y_pred = adaboost.predict(X_test)
    acc = accuracy_score(y_test, y_pred)
    adaboost_scores.append(acc)
    print(f"n_estimators={n:3d}，测试集准确率：{acc:.4f}")

# 提取AdaBoost每一轮的误差率与分类器权重
adaboost_full = AdaBoostClassifier(
    estimator=DecisionTreeClassifier(max_depth=1, random_state=42),
    n_estimators=50,
    learning_rate=1.0,
    random_state=42
)
adaboost_full.fit(X_train, y_train)
estimator_weights = adaboost_full.estimator_weights_
estimator_errors = adaboost_full.estimator_errors_

# 绘制AdaBoost权重&误差曲线
plt.figure(figsize=(10,4))
plt.subplot(1,2,1)
plt.plot(range(1, len(estimator_weights)+1), estimator_weights, 'b-o')
plt.xlabel("弱分类器序号")
plt.ylabel("分类器权重 α")
plt.title("AdaBoost 各弱分类器权重")
plt.grid(True)

plt.subplot(1,2,2)
plt.plot(range(1, len(estimator_errors)+1), estimator_errors, 'r-o')
plt.xlabel("弱分类器序号")
plt.ylabel("分类误差率 ε")
plt.title("AdaBoost 各弱分类器误差率")
plt.grid(True)
plt.tight_layout()
plt.show()

# ====================== 4. 随机森林 + OOB + 特征重要性 ======================
print("\n" + "="*60)
print("【4. 随机森林模型】")
rf_scores = []
rf_oob_scores = []
for n in n_estimators_list:
    rf = RandomForestClassifier(
        n_estimators=n,
        max_depth=3,
        random_state=42,
        oob_score=True
        # n_jobs=-1 删掉
    )
    rf.fit(X_train, y_train)
    y_pred = rf.predict(X_test)
    acc = accuracy_score(y_test, y_pred)
    rf_scores.append(acc)
    rf_oob_scores.append(rf.oob_score_)
    print(f"n_estimators={n:3d}，测试集准确率：{acc:.4f}，OOB分数：{rf.oob_score_:.4f}")

# 特征重要性可视化
rf_best = RandomForestClassifier(n_estimators=100, max_depth=3, random_state=42, oob_score=True)
rf_best.fit(X_train, y_train)
sorted_idx = np.argsort(rf_best.feature_importances_)[::-1]
top_k = 15
top_idx = sorted_idx[:top_k]
feature_names = cancer.feature_names[top_idx]
feature_import = rf_best.feature_importances_[top_idx]

plt.figure(figsize=(10,6))
plt.barh(range(top_k), feature_import)
plt.yticks(range(top_k), feature_names)
plt.xlabel("特征重要性")
plt.title("随机森林 Top15 特征重要性")
plt.gca().invert_yaxis()
plt.tight_layout()
plt.show()

# ====================== 5. 附加：XGBoost & LightGBM ======================
print("\n" + "="*60)
print("【5. XGBoost & LightGBM】")
xgb = XGBClassifier(
    n_estimators=100, max_depth=3, learning_rate=0.1,
    random_state=42, eval_metric='logloss'
)
xgb.fit(X_train, y_train)
acc_xgb = accuracy_score(y_test, xgb.predict(X_test))
print(f"XGBoost 测试集准确率：{acc_xgb:.4f}")

lgbm = LGBMClassifier(
    n_estimators=100, max_depth=3, learning_rate=0.1,
    random_state=42, verbose=-1
)
lgbm.fit(X_train, y_train)
acc_lgbm = accuracy_score(y_test, lgbm.predict(X_test))
print(f"LightGBM 测试集准确率：{acc_lgbm:.4f}")

# ====================== 6. 5折交叉验证 ======================
print("\n" + "="*60)
print("【6. 5折交叉验证结果】")
models = {
    '单棵决策树': DecisionTreeClassifier(random_state=42),
    'Bagging': BaggingClassifier(
        estimator=DecisionTreeClassifier(random_state=42),
        n_estimators=100, random_state=42
    ),
    'AdaBoost': AdaBoostClassifier(
        estimator=DecisionTreeClassifier(max_depth=1, random_state=42),
        n_estimators=100, random_state=42
    ),
    '随机森林': RandomForestClassifier(
        n_estimators=100, max_depth=3, random_state=42, oob_score=True
    ),
    'XGBoost': XGBClassifier(n_estimators=100, max_depth=3, learning_rate=0.1,random_state=42,eval_metric='logloss'),
    'LightGBM': LGBMClassifier(n_estimators=100, max_depth=3, learning_rate=0.1,random_state=42,verbose=-1)
}
print(f"{'模型':<12} {'交叉验证均值':<12} {'标准差':<10}")
print("-" * 40)
cv_result = {}
for name, model in models.items():
    scores = cross_val_score(model, X, y, cv=5, scoring='accuracy')
    cv_result[name] = (scores.mean(), scores.std())
    print(f"{name:<12} {scores.mean():.4f}       {scores.std():.4f}")

# ====================== 7. 综合可视化 ======================
# 图1：准确率随n_estimators变化折线图
plt.figure(figsize=(10,6))
plt.plot(n_estimators_list, bagging_scores, marker='o', label="Bagging")
plt.plot(n_estimators_list, adaboost_scores, marker='s', label="AdaBoost")
plt.plot(n_estimators_list, rf_scores, marker='^', label="随机森林")
plt.axhline(y=acc_dt, color='gray', linestyle='--', label="单棵决策树(基线)")
plt.xlabel("基学习器数量 n_estimators")
plt.ylabel("测试集准确率")
plt.title("集成模型准确率随基学习器数量变化")
plt.legend()
plt.grid(True)
plt.tight_layout()
plt.show()

# 图2：各模型测试集准确率柱状对比图
model_names = ["单棵决策树","Bagging","AdaBoost","随机森林","XGBoost","LightGBM"]
test_accs = [acc_dt, bagging_scores[2], adaboost_scores[2], rf_scores[2], acc_xgb, acc_lgbm]
plt.figure(figsize=(10,6))
plt.bar(model_names, test_accs)
plt.ylabel("测试集准确率")
plt.title("各模型测试集准确率对比")
plt.xticks(rotation=15)
plt.ylim(0.85, 1.0)
plt.grid(axis='y', alpha=0.3)
plt.tight_layout()
plt.show()
