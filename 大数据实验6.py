import pandas as pd
import matplotlib.pyplot as plt
from scipy.stats import spearmanr
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error
from mpl_chord_diagram import chord_diagram

plt.rcParams["font.sans-serif"] = ["SimHei"]
plt.rcParams["axes.unicode_minus"] = False

# ===================== 1. 读取原始数据 =====================
file_path = r"C:\Users\方越\Desktop\大数据采集实验六\RealFrame_film_UTF8_rec.csv"
df = pd.read_csv(file_path, encoding="gbk")
print("原始数据字段：")
print(df.columns.tolist())

# ===================== 2. 数据集划分：训练集 / 测试集 =====================
# 测试集影片：港囧、疯狂动物、美国队长3
test_film_list = ["港囧", "疯狂动物", "美国队长3"]
df_test = df[df["film_names"].isin(test_film_list)].copy()
df_train = df[~df["film_names"].isin(test_film_list)].copy()

# 保存划分好的文件（对应你要求的文件名）
df_train.to_csv(r"C:\Users\方越\Desktop\大数据采集实验六\RealFrame_film_UTF8_train_rec.csv", encoding="utf-8-sig", index=False)
df_test.to_csv(r"C:\Users\方越\Desktop\大数据采集实验六\RealFrame_film_UTF8_test_rec.csv", encoding="utf-8-sig", index=False)
print(f"\n训练集数量：{len(df_train)}  测试集数量：{len(df_test)}")

# ===================== 3. 占比分析柱状图：各影院放映场次 shows =====================
cinema_show_group = df.groupby("cinema_names")["shows"].sum().reset_index()
cinema_show_group.columns = ["cinema_names", "总场次"]
# 取前20，防止图太挤
cinema_show_top20 = cinema_show_group.sort_values("总场次", ascending=False).head(20)

plt.figure(figsize=(12, 6))
plt.bar(cinema_show_top20["cinema_names"], cinema_show_top20["总场次"], color="#4472C4")
plt.xticks(rotation=45, ha="right")
plt.xlabel("影院名称")
plt.ylabel("放映总场次")
plt.title("各影院放映场次占比分析（Top20影院）")
plt.tight_layout()
plt.show()

# ===================== 4. Spearman相关性 + 和弦图 =====================
# 选定分析变量：影厅movie_hall、上映月份release_month、场次shows、观影人次visits、票房box_office
corr_cols = ["movie_hall", "release_month", "shows", "visits", "box_office"]
corr_df = df[corr_cols].dropna()
corr_matrix = pd.DataFrame(index=corr_cols, columns=corr_cols)

for i, col1 in enumerate(corr_cols):
    for j, col2 in enumerate(corr_cols):
        rho, p = spearmanr(corr_df[col1], corr_df[col2])
        corr_matrix.loc[col1, col2] = rho

corr_matrix = corr_matrix.astype(float)
print("\n===== Spearman秩相关系数矩阵 =====")
print(corr_matrix)

# 和弦图
plt.figure(figsize=(8, 8))
chord_diagram(corr_matrix.values, names=corr_cols, alpha=0.7)
plt.title("变量相关性和弦图（Spearman）")
plt.tight_layout()
plt.show()

# ===================== 5. SQL规约示例（这里只是语句，python内可配合sqlite，你写报告直接粘贴这段sql） =====================
"""
-- SQL 数据规约示例：聚合各影院单部电影平均票房
SELECT film_names, cinema_names, AVG(box_office) AS avg_boxoffice, SUM(shows) AS sum_shows
FROM film_data
GROUP BY film_names, cinema_names;
"""

# ===================== 6. 随机森林回归模型训练与预测 =====================
# 特征：movie_hall,release_month,shows,visits
feature_cols = ["movie_hall", "release_month", "shows", "visits"]
target_col = "box_office"

X_train = df_train[feature_cols].dropna()
y_train = df_train.loc[X_train.index, target_col]
X_test = df_test[feature_cols].dropna()
y_test_real = df_test.loc[X_test.index, target_col]

# 随机森林回归
rf = RandomForestRegressor(n_estimators=100, random_state=42)
rf.fit(X_train, y_train)
y_test_pred = rf.predict(X_test)

# 预测结果存入测试集副本
df_test_pred = df_test.copy()
df_test_pred = df_test_pred.loc[X_test.index]
df_test_pred["预测票房"] = y_test_pred

# ===================== 7. 单独提取【疯狂动物】，按影院聚合：真实平均票房 vs 预测平均票房 =====================
df_crazy = df_test_pred[df_test_pred["film_names"] == "疯狂动物"].copy()
res_compare = df_crazy.groupby("cinema_names").agg(
    真实平均票房=("box_office", "mean"),
    预测平均票房=("预测票房", "mean")
).reset_index()

print("\n===== 疯狂动物：各影院真实平均票房 VS 预测平均票房 =====")
print(res_compare)

# 绘图对比（疯狂动物 真实vs预测散点）
plt.figure(figsize=(8, 6))
plt.scatter(res_compare["真实平均票房"], res_compare["预测平均票房"], c="#ED7D31", alpha=0.7)
maxv = max(res_compare["真实平均票房"].max(), res_compare["预测平均票房"].max())
plt.plot([0, maxv], [0, maxv], "r--", label="理想拟合线 y=x")
plt.xlabel("真实平均票房")
plt.ylabel("预测平均票房")
plt.title("疯狂动物：各影院真实平均票房与随机森林预测平均票房对比")
plt.legend()
plt.grid(alpha=0.3)
plt.tight_layout()
plt.show()

# 模型评估指标
mae = mean_absolute_error(y_test_real, y_test_pred)
mse = mean_squared_error(y_test_real, y_test_pred)
print(f"\n测试集整体评估：MAE={mae:.2f}, MSE={mse:.2f}")
