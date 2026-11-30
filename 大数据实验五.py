import pandas as pd
import matplotlib.pyplot as plt
import math

# ===================== 读取数据 =====================
file_path = r"C:\Users\方越\Desktop\大数据实验五\test_data.xlsx"
df = pd.read_excel(file_path)

# ===================== 数据预处理 =====================
print("原始数据形状：", df.shape)
df = df.dropna(subset=["层号"])
print("删除层号缺失后：", df.shape)

df["渗透率"] = df["渗透率"].fillna(df["渗透率"].median())
df["有效顶深"] = df["有效顶深"].fillna(0)
df["有效厚度"] = df["有效厚度"].fillna(0)

if "射孔" in df.columns:
    df = df.drop(columns=["射孔"])

before = len(df)
df = df.drop_duplicates()
print("删除重复行：", before - len(df))
print("清洗后数据形状：", df.shape)

# ===================== 全局绘图设置 =====================
plt.rcParams["font.sans-serif"] = ["SimHei"]
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["axes.linewidth"] = 1.2
plt.rcParams["grid.linewidth"] = 0.8

save_path = r"C:\Users\方越\Desktop\大数据实验五"

# ==================================================
# 图1：柱状图 —— 前15层有效厚度对比（过滤有效厚度>0）
# ==================================================
plt.figure(figsize=(9, 6), dpi=120)
# 过滤：只保留有效厚度大于0的数据
df_bar = df[df["有效厚度"] > 0]
sample_bar = df_bar.head(15).copy()

plt.bar(
    sample_bar["层号"],
    sample_bar["有效厚度"],
    color="#3b74b8",
    width=0.65,
    edgecolor="#224b7a",
    linewidth=0.8
)

plt.title("柱状图：储层有效厚度对比（前15层有效样本）", fontsize=13, pad=12)
plt.xlabel("层号", fontsize=11)
plt.ylabel("有效厚度 (m)", fontsize=11)
plt.xticks(rotation=45)
plt.grid(axis="y", alpha=0.3, linestyle="--")
plt.gca().set_axisbelow(True)
plt.tight_layout()
plt.savefig(save_path + r"\柱状图_有效厚度.png", dpi=300, bbox_inches="tight")
plt.show()
print("✅ 已生成：柱状图_有效厚度.png")

# ==================================================
# 图2：折线图 —— 砂岩厚度随埋深变化（过滤砂岩厚度>0）
# ==================================================
plt.figure(figsize=(9, 6), dpi=120)
df_line_all = df[df["砂岩厚度"] > 0].copy()
df_sort = df_line_all.sort_values("砂岩顶深")
df_line = df_sort.iloc[::80, :]

plt.plot(
    df_line["砂岩顶深"],
    df_line["砂岩厚度"],
    color="#c45c28",
    linewidth=1.4,
    marker="o",
    markersize=3,
    alpha=0.85
)

plt.title("折线图：砂岩厚度随埋深变化", fontsize=13, pad=12)
plt.xlabel("砂岩顶深 (m)", fontsize=11)
plt.ylabel("砂岩厚度 (m)", fontsize=11)
plt.grid(alpha=0.3, linestyle="--")
plt.gca().set_axisbelow(True)
plt.tight_layout()
plt.savefig(save_path + r"\折线图_砂岩厚度_埋深.png", dpi=300, bbox_inches="tight")
plt.show()
print("✅ 已生成：折线图_砂岩厚度_埋深.png")

# ==================================================
# 图3：饼图【重点优化：左右分组，纵向错开标注，不再扎堆】
# 饼图统计的是水淹级别数量，厚度为0也是一条样本，这里保留统计，不需要过滤
# ==================================================
plt.figure(figsize=(10, 9), dpi=120)
flood_count = df["水淹级别"].value_counts()
labels = [f"水淹级别{int(k)}" for k in flood_count.index]
values = flood_count.values
pie_colors = ["#4077b5","#d46330","#777777","#e6b038","#4c88c9"]

wedges, texts = plt.pie(values, colors=pie_colors, startangle=90)

# 分开存放左右两侧的标注，用来错开y位置
left_annots = []
right_annots = []

for i, w in enumerate(wedges):
    ang = (w.theta2 + w.theta1) / 2
    x = math.cos(math.radians(ang))
    y = math.sin(math.radians(ang))
    txt = f"{labels[i]}\n{values[i]}条，{values[i]/sum(values)*100:.1f}%"
    if x > 0:
        right_annots.append((x, y, txt))
    else:
        left_annots.append((x, y, txt))

# 右侧（x>0）从上到下依次排布，y坐标递减错开
base_offset_y = 0.9
step_y = 0.32
for idx, (x, y, txt) in enumerate(right_annots):
    out_y = base_offset_y - idx * step_y
    plt.annotate(txt,
                 xy=(x, y),
                 xytext=(1.4, out_y),
                 arrowprops=dict(arrowstyle="->", color="black", lw=0.8),
                 horizontalalignment="left",
                 va="center",
                 fontsize=9.5)

# 左侧（x<0）从上到下依次排布
for idx, (x, y, txt) in enumerate(left_annots):
    out_y = base_offset_y - idx * step_y
    plt.annotate(txt,
                 xy=(x, y),
                 xytext=(-1.4, out_y),
                 arrowprops=dict(arrowstyle="->", color="black", lw=0.8),
                 horizontalalignment="right",
                 va="center",
                 fontsize=9.5)

plt.title("饼图：储层水淹级别分布占比", fontsize=13, pad=15)
plt.tight_layout()
plt.savefig(save_path + r"\饼图_水淹级别_错开引线版.png", dpi=300, bbox_inches="tight")
plt.show()
print("✅ 已生成：饼图_水淹级别_错开引线版.png")

# ==================================================
# 图4：散点图 —— 砂岩厚度与有效厚度相关性（过滤两个厚度都大于0）
# ==================================================
plt.figure(figsize=(9, 6), dpi=120)
df_scatter = df[(df["砂岩厚度"] > 0) & (df["有效厚度"] > 0)]
scatter_df = df_scatter.sample(n=700, random_state=42)

plt.scatter(
    scatter_df["砂岩厚度"],
    scatter_df["有效厚度"],
    color="#3886c7",
    alpha=0.65,
    s=18,
    edgecolors="#205580",
    linewidth=0.3
)

plt.title("散点图：砂岩厚度与有效厚度相关性", fontsize=13, pad=12)
plt.xlabel("砂岩厚度 (m)", fontsize=11)
plt.ylabel("有效厚度 (m)", fontsize=11)
plt.grid(alpha=0.3, linestyle="--")
plt.gca().set_axisbelow(True)
plt.tight_layout()
plt.savefig(save_path + r"\散点图_砂岩厚度_有效厚度.png", dpi=300, bbox_inches="tight")
plt.show()
print("✅ 已生成：散点图_砂岩厚度_有效厚度.png")
