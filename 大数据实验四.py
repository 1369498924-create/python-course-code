# -*- coding: utf-8 -*-
import pandas as pd
import numpy as np
import os

# ===================== 任务一：验证PPT4、5、7、9页缺失值示例 10分 =====================
print("="*60)
print("==========任务一：PPT缺失数据实验演示==========")
a = pd.Series([12.0,22.0,45.0,23.0,np.nan,np.nan,66.0,54.0,np.nan,99.0])
print("原始Series a：")
print(a)

print("\n1. isnull()结果：缺失为True")
print(a.isnull())

print("\n2. notnull()结果：非缺失返回True")
print(a.notnull())

print("\n3. dropna() 删除含有缺失值记录：")
a_drop = a.dropna()
print(a_drop)

s = pd.Series([1.0,2.0,3.0,np.nan,3.0,4.0,5.0,5.0,5.0,5.0,
               np.nan,np.nan,6.0,6.0,7.0,12.0,2.0,np.nan,3.0,3.0])
print("\nPPT原始带缺失序列s：")
print(s)

s_mean_fill = s.fillna(s.mean())
print("\n>>>均值填充结果：")
print(s_mean_fill)

mode_val = s.mode()[0]
s_mode_fill = s.fillna(mode_val)
print("\n>>>众数填充结果：")
print(s_mode_fill)


# ===================== 任务二：data.csv Age字段缺失处理 30分 =====================
print("\n" + "="*60)
print("==========任务二 data.csv Age字段缺失值处理==========")
csv_path = r"C:\Users\方越\Desktop\大数据采集与预处理B实验四\data.csv"
df = pd.read_csv(csv_path, encoding="utf-8-sig")

df_mean = df.copy()
df_median = df.copy()
df_mode = df.copy()

age_mean = df["Age"].mean()
age_median = df["Age"].median()
age_mode = df["Age"].mode()[0]

print(f"Age 平均值：{age_mean:.2f}")
print(f"Age 中位数：{age_median}")
print(f"Age 众数：{age_mode}")

df_mean["Age"] = df_mean["Age"].fillna(age_mean)
df_median["Age"] = df_median["Age"].fillna(age_median)
df_mode["Age"] = df_mode["Age"].fillna(age_mode)

print("\n【均值填充后Age前10行】")
print(df_mean["Age"].head(10))
print("\n【中位数填充后Age前10行】")
print(df_median["Age"].head(10))
print("\n【众数填充后Age前10行】")
print(df_mode["Age"].head(10))

df_mean.to_csv("data_Age_均值填充.csv",index=False,encoding="utf-8-sig")
df_median.to_csv("data_Age_中位数填充.csv",index=False,encoding="utf-8-sig")
df_mode.to_csv("data_Age_众数填充.csv",index=False,encoding="utf-8-sig")
print("\n>>>任务二输出文件已生成")


# ===================== 任务三：三表集成 60分 =====================
print("\n" + "="*60)
print("==========任务三 三表数据集成==========")
excel_path = r"C:\Users\方越\Desktop\大数据采集与预处理B实验四\Supply Chain and Sales Datasets.xlsx"

df_order = pd.read_excel(excel_path, sheet_name="Retail_Order")
df_product = pd.read_excel(excel_path, sheet_name="Product")
df_customer = pd.read_excel(excel_path, sheet_name="Customer")

print("\n====调试：各工作表真实列名 ====")
print("Retail_Order列：",df_order.columns.tolist())
print("Product列：",df_product.columns.tolist())
print("Customer列：",df_customer.columns.tolist())

# (1)消除冗余，去重
df_product = df_product.drop_duplicates()
df_customer = df_customer.drop_duplicates()
print(f"\n去重后 Product行数：{len(df_product)}")
print(f"去重后 Customer行数：{len(df_customer)}")

# 表连接
temp_df = pd.merge(
    left=df_order,
    right=df_customer,
    on="Customer ID",
    how="left"
)
df_final_all = pd.merge(
    left=temp_df,
    right=df_product,
    on="Product ID",
    how="left"
)

print("\n====合并完成后总表全部列名【重点看这里】====")
all_cols = df_final_all.columns.tolist()
for c in all_cols:
    print(f"'{c}'")

# ----------------------
# 关键：根据上面控制台打印出来真实存在的列，筛选；只保留真实存在的列
# 先不强行指定PPT全部理想列（源Excel缺少Latitude、Longitude、Retail People、Reason、Unit Cost、Unit Price）
# ----------------------
df_final_all = df_final_all[all_cols]

print(f"\n三表集成完成，总表行数：{len(df_final_all)}")
print("\n集成总表前5行预览：")
print(df_final_all.head())

out_file = "三表集成结果.csv"
df_final_all.to_csv(out_file, index=False, encoding="utf-8-sig")
print(f"\n✅三表集成结果完整路径：{os.path.abspath(out_file)}")


sql_text = """
--1、消除Product表冗余
CREATE TABLE Product_new AS SELECT DISTINCT * FROM Product;
--消除Customer表冗余
CREATE TABLE Customer_new AS SELECT DISTINCT * FROM Customer;

--2、三表集成
CREATE TABLE retail_total AS
SELECT ro.*, cu.*, pr.*
FROM Retail_Order ro
LEFT JOIN Customer_new cu ON ro.`Customer ID` = cu.`Customer ID`
LEFT JOIN Product_new pr ON ro.`Product ID` = pr.`Product ID`;
"""
print("\n" + "-"*50)
print("【数据库SQL语句，用于实验报告抄写】")
print(sql_text)
