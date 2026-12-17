"""饮食记录导出 Excel（给医生看）

三张表：
  1. 每日汇总 —— 每天的总热量和九项营养，附「钠偏高 / 热量偏高 / 蛋白偏低」这类粗标
  2. 饮食明细 —— 每一餐吃了什么、份数、单项营养
  3. 档案与说明 —— 身高体重 BMI、目标/疾病、当前每日目标、平均摄入、免责声明

说明：数据全部来自用户自己记录，不是医学检测结果；表里明确写了这一点。
"""
from __future__ import annotations

import io
from datetime import date, timedelta

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ..数据库连接.连接 import one, rows
from ..工具函数 import num, parse_tags
from .营养计算 import get_targets, metabolism

品牌绿 = "2E7D32"
浅绿 = "E8F5E9"
灰字 = "666666"

营养列 = [
    ("calories", "热量", "千卡"),
    ("protein", "蛋白质", "g"),
    ("carbs", "碳水化合物", "g"),
    ("fat", "脂肪", "g"),
    ("fiber", "膳食纤维", "g"),
    ("vitaminA", "维生素A", "μg"),
    ("vitaminC", "维生素C", "mg"),
    ("calcium", "钙", "mg"),
    ("iron", "铁", "mg"),
    ("sodium", "钠", "mg"),
]

餐次中文 = {"breakfast": "早餐", "lunch": "午餐", "dinner": "晚餐", "snack": "加餐"}

细边框 = Border(
    left=Side(style="thin", color="D9D9D9"),
    right=Side(style="thin", color="D9D9D9"),
    top=Side(style="thin", color="D9D9D9"),
    bottom=Side(style="thin", color="D9D9D9"),
)


def _表头(ws, 标题, 范围说明, 列数):
    """写导出表的大标题和统计范围说明，并合并单元格、设字号底色。"""
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=列数)
    cell = ws.cell(row=1, column=1, value=标题)
    cell.font = Font(size=16, bold=True, color=品牌绿)
    cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 28

    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=列数)
    note = ws.cell(row=2, column=1, value=范围说明)
    note.font = Font(size=10, color=灰字)
    note.alignment = Alignment(horizontal="center", vertical="center")


def _写表头行(ws, row, headers):
    """写一行列名，带底色、加粗、居中。"""
    for col, text in enumerate(headers, start=1):
        cell = ws.cell(row=row, column=col, value=text)
        cell.font = Font(bold=True, color="FFFFFF", size=10)
        cell.fill = PatternFill("solid", fgColor=品牌绿)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = 细边框
    ws.row_dimensions[row].height = 26
    ws.freeze_panes = f"A{row + 1}"


def _样式数据行(ws, row, 列数, 斑马=False):
    """给数据行套样式：细边框、居中，斑马行加浅底色，长表格更好读。"""
    for col in range(1, 列数 + 1):
        cell = ws.cell(row=row, column=col)
        cell.border = 细边框
        cell.font = Font(size=10)
        cell.alignment = Alignment(horizontal="center", vertical="center")
        if 斑马:
            cell.fill = PatternFill("solid", fgColor=浅绿)


def _设列宽(ws, widths):
    """按列设置宽度，避免日期和菜名被挤成 ###。"""
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width


def _日期范围(start: str | None, end: str | None) -> tuple[str, str]:
    """规整导出用的起止日期：都没传就默认最近 7 天，只传一个就补齐另一端。"""
    end_d = date.today()
    if end:
        try:
            end_d = date.fromisoformat(end)
        except ValueError:
            pass
    start_d = end_d - timedelta(days=29)
    if start:
        try:
            start_d = date.fromisoformat(start)
        except ValueError:
            pass
    if start_d > end_d:
        start_d, end_d = end_d, start_d
    return start_d.isoformat(), end_d.isoformat()


def _达标备注(每日: dict, targets: dict) -> str:
    """按当天各项营养与目标值的对比，给一句人话备注（如蛋白偏低、钠偏高）。"""
    提示 = []
    if num(每日["sodium"]) > num(targets["sodium"]) * 1.2:
        提示.append("钠偏高")
    if num(每日["calories"]) > num(targets["calories"]) * 1.15:
        提示.append("热量偏高")
    if num(每日["protein"]) < num(targets["protein"]) * 0.8:
        提示.append("蛋白质偏低")
    if num(每日["fiber"]) < num(targets["fiber"]) * 0.7:
        提示.append("膳食纤维偏少")
    return "；".join(提示) or "—"


def 导出(user_id: int, start: str | None = None, end: str | None = None):
    """返回 (xlsx字节, 文件名, 餐次条数, 明细条数)"""
    # 方法：Excel 生成：openpyxl 写三张表（每日汇总、饮食明细、档案与说明），表头样式与列宽统一设置，附达标粗标与免责声明。
    起, 止 = _日期范围(start, end)

    record_rows = rows(
        """SELECT id, meal_date, meal_type, total_calories, total_protein, total_carbs, total_fat,
                  total_fiber, total_vitamin_a, total_vitamin_c, total_calcium, total_iron, total_sodium, note
           FROM `三餐记录`
           WHERE user_id = :uid AND meal_date BETWEEN :s AND :e
           ORDER BY meal_date, FIELD(meal_type, 'breakfast','lunch','dinner','snack'), id""",
        {"uid": user_id, "s": 起, "e": 止},
    )
    明细 = rows(
        """SELECT mr.meal_date, mr.meal_type, mi.dish_name, mi.portion, mi.calories, mi.protein,
                  mi.carbs, mi.fat, mi.fiber, mi.vitamin_a, mi.vitamin_c, mi.calcium, mi.iron, mi.sodium
           FROM `餐次明细` mi JOIN `三餐记录` mr ON mr.id = mi.meal_record_id
           WHERE mr.user_id = :uid AND mr.meal_date BETWEEN :s AND :e
           ORDER BY mr.meal_date, FIELD(mr.meal_type, 'breakfast','lunch','dinner','snack'), mi.id""",
        {"uid": user_id, "s": 起, "e": 止},
    )

    每日: dict[str, dict] = {}
    for r in record_rows:
        日 = str(r["meal_date"])[:10]
        item = 每日.setdefault(日, {"calories": 0.0, "protein": 0.0, "carbs": 0.0, "fat": 0.0,
                                  "fiber": 0.0, "vitaminA": 0.0, "vitaminC": 0.0,
                                  "calcium": 0.0, "iron": 0.0, "sodium": 0.0, "meals": 0})
        item["meals"] += 1
        for key, _, _ in 营养列:
            item[key] += num(r.get("total_" + {"calories": "calories", "protein": "protein",
                                               "carbs": "carbs", "fat": "fat", "fiber": "fiber",
                                               "vitaminA": "vitamin_a", "vitaminC": "vitamin_c",
                                               "calcium": "calcium", "iron": "iron",
                                               "sodium": "sodium"}[key]))

    profile = one("SELECT * FROM `健康档案` WHERE user_id = :uid", {"uid": user_id}) or {}
    user = one("SELECT username, nickname FROM `用户账号` WHERE id = :uid", {"uid": user_id}) or {}
    targets = get_targets(user_id)
    档案 = metabolism(profile) if profile.get("height") and profile.get("weight") and profile.get("age") else {}
    体型 = 档案.get("bodyType") if 档案 else ""
    if isinstance(体型, dict):
        体型 = 体型.get("label") or 体型.get("key") or ""

    wb = Workbook()

    # ---------- 每日汇总 ----------
    ws = wb.active
    ws.title = "每日汇总"
    headers = ["日期", "餐次", "热量(千卡)", "蛋白质(g)", "碳水(g)", "脂肪(g)", "膳食纤维(g)",
               "维生素A(μg)", "维生素C(mg)", "钙(mg)", "铁(mg)", "钠(mg)", "粗判备注"]
    _表头(ws, "每日营养汇总", f"数据范围：{起} 至 {止}；共 {len(record_rows)} 餐，{len(每日)} 天", len(headers))
    _写表头行(ws, 3, headers)

    row_idx = 4
    合计 = {key: 0.0 for key, _, _ in 营养列}
    if not 每日:
        ws.merge_cells(start_row=4, start_column=1, end_row=4, end_column=len(headers))
        c = ws.cell(row=4, column=1, value="所选范围内还没有饮食记录，先在「记录」页记一餐再导出。")
        c.font = Font(size=11, color="C62828")
        c.alignment = Alignment(horizontal="center")
        row_idx = 5
    else:
        for i, (日, v) in enumerate(sorted(每日.items())):
            ws.cell(row=row_idx, column=1, value=日)
            ws.cell(row=row_idx, column=2, value=v["meals"])
            for col, (key, _, unit) in enumerate(营养列, start=3):
                val = round(v[key], 1)
                ws.cell(row=row_idx, column=col, value=val)
                ws.cell(row=row_idx, column=col).number_format = "0.0"
                合计[key] += v[key]
            ws.cell(row=row_idx, column=13, value=_达标备注(v, targets))
            _样式数据行(ws, row_idx, len(headers), 斑马=(i % 2 == 1))
            ws.row_dimensions[row_idx].height = 22
            row_idx += 1

        # 合计 / 平均每日
        ws.cell(row=row_idx, column=1, value="合计").font = Font(bold=True)
        ws.cell(row=row_idx, column=2, value=len(record_rows)).font = Font(bold=True)
        for col, (key, _, _) in enumerate(营养列, start=3):
            c = ws.cell(row=row_idx, column=col, value=round(合计[key], 1))
            c.number_format = "0.0"
            c.font = Font(bold=True)
        for col in range(1, len(headers) + 1):
            ws.cell(row=row_idx, column=col).fill = PatternFill("solid", fgColor=浅绿)
            ws.cell(row=row_idx, column=col).border = 细边框
            ws.cell(row=row_idx, column=col).alignment = Alignment(horizontal="center")
        row_idx += 1

        ws.cell(row=row_idx, column=1, value="平均/天")
        ws.cell(row=row_idx, column=2, value=f"{len(每日)} 天")
        for col, (key, _, _) in enumerate(营养列, start=3):
            c = ws.cell(row=row_idx, column=col, value=round(合计[key] / max(len(每日), 1), 1))
            c.number_format = "0.0"
        for col in range(1, len(headers) + 1):
            ws.cell(row=row_idx, column=col).font = Font(size=10, italic=True)
            ws.cell(row=row_idx, column=col).border = 细边框
            ws.cell(row=row_idx, column=col).alignment = Alignment(horizontal="center")

    _设列宽(ws, [12, 8, 12, 12, 10, 10, 12, 13, 13, 9, 8, 10, 26])

    # ---------- 饮食明细 ----------
    ws2 = wb.create_sheet("饮食明细")
    h2 = ["日期", "餐次", "菜品", "份数", "热量(千卡)", "蛋白质(g)", "碳水(g)", "脂肪(g)",
          "膳食纤维(g)", "维生素A(μg)", "维生素C(mg)", "钙(mg)", "铁(mg)", "钠(mg)"]
    _表头(ws2, "每餐吃了什么", f"数据范围：{起} 至 {止}；共 {len(明细)} 道菜", len(h2))
    _写表头行(ws2, 3, h2)
    r2 = 4
    if not 明细:
        ws2.merge_cells(start_row=4, start_column=1, end_row=4, end_column=len(h2))
        c = ws2.cell(row=4, column=1, value="所选范围内没有菜品明细。")
        c.font = Font(size=11, color="C62828")
        c.alignment = Alignment(horizontal="center")
    else:
        for i, d in enumerate(明细):
            份 = num(d["portion"]) or 1
            vals = [str(d["meal_date"])[:10], 餐次中文.get(d["meal_type"], d["meal_type"] or ""),
                    d["dish_name"], 份]
            for key in ("calories", "protein", "carbs", "fat", "fiber",
                        "vitamin_a", "vitamin_c", "calcium", "iron", "sodium"):
                v = num(d[key])
                # 库里 protein/carbs/fat/钙/铁/钠 存的是「一份」的值，热量与纤维/维生素已乘过份数
                if key in ("protein", "carbs", "fat", "calcium", "iron", "sodium"):
                    v *= 份
                vals.append(round(v, 1))
            for col, val in enumerate(vals, start=1):
                ws2.cell(row=r2, column=col, value=val)
            for col in range(5, len(h2) + 1):
                ws2.cell(row=r2, column=col).number_format = "0.0"
            _样式数据行(ws2, r2, len(h2), 斑马=(i % 2 == 1))
            ws2.row_dimensions[r2].height = 20
            r2 += 1
    _设列宽(ws2, [12, 8, 18, 8, 12, 11, 10, 10, 13, 13, 13, 9, 8, 10])

    # ---------- 档案与说明 ----------
    ws3 = wb.create_sheet("档案与说明")
    _表头(ws3, "个人档案与指标说明", "导出给医生参考：请结合临床，本表不是医学检测结果", 4)

    档案行 = [
        ("姓名 / 学号", f"{user.get('nickname') or ''} / {user.get('username') or ''}"),
        ("性别 / 年龄", f"{'男' if (profile.get('gender') or 'male') == 'male' else '女'} / {profile.get('age') or '—'} 岁"),
        ("身高 / 体重", f"{num(profile.get('height')):.0f} cm / {num(profile.get('weight')):.1f} kg"),
        ("BMI", f"{num(档案.get('bmi')):.1f}" if 档案 else "—"),
        ("体脂率（估算）", f"{num(档案.get('bodyFat')):.1f}%" if 档案 else "—"),
        ("体型（估算）", 体型 or "—"),
        ("饮食目标", 档案.get("goalLabel") or profile.get("goal") or "—"),
        ("饮食限制", "、".join(parse_tags(profile.get("diet_style"))) or "无"),
        ("疾病标签", "、".join(parse_tags(profile.get("conditions"))) or "无"),
        ("当前身材 / 目标身材", f"{profile.get('body_shape') or '未填'} → {profile.get('target_shape') or '未填'}"),
        ("数据范围", f"{起} 至 {止}"),
        ("导出时间", date.today().isoformat()),
    ]
    r3 = 4
    for k, v in 档案行:
        ws3.cell(row=r3, column=1, value=k).font = Font(bold=True, size=10)
        ws3.cell(row=r3, column=1).fill = PatternFill("solid", fgColor=浅绿)
        ws3.merge_cells(start_row=r3, start_column=2, end_row=r3, end_column=4)
        ws3.cell(row=r3, column=2, value=v).font = Font(size=10)
        for col in range(1, 5):
            ws3.cell(row=r3, column=col).border = 细边框
            ws3.cell(row=r3, column=col).alignment = Alignment(vertical="center")
        r3 += 1

    # 每日目标
    r3 += 1
    ws3.merge_cells(start_row=r3, start_column=1, end_row=r3, end_column=4)
    ws3.cell(row=r3, column=1, value="当前每日目标（按身高体重 + 目标/疾病自动算）").font = Font(bold=True, color=品牌绿)
    r3 += 1
    for key, 名, 单位 in 营养列:
        ws3.cell(row=r3, column=1, value=f"{名}({单位})").font = Font(size=10)
        ws3.cell(row=r3, column=2, value=round(num(targets.get(key)), 1)).number_format = "0.0"
        for col in (1, 2):
            ws3.cell(row=r3, column=col).border = 细边框
        r3 += 1

    # 平均每日摄入
    r3 += 1
    ws3.merge_cells(start_row=r3, start_column=1, end_row=r3, end_column=4)
    ws3.cell(row=r3, column=1, value="所选范围平均每日摄入").font = Font(bold=True, color=品牌绿)
    r3 += 1
    for key, 名, 单位 in 营养列:
        ws3.cell(row=r3, column=1, value=f"{名}({单位})").font = Font(size=10)
        ws3.cell(row=r3, column=2, value=round(合计.get(key, 0) / max(len(每日), 1), 1) if 每日 else 0).number_format = "0.0"
        for col in (1, 2):
            ws3.cell(row=r3, column=col).border = 细边框
        r3 += 1

    # 免责声明
    r3 += 2
    ws3.merge_cells(start_row=r3, start_column=1, end_row=r3 + 3, end_column=4)
    c = ws3.cell(row=r3, column=1, value=(
        "说明：本表数据来自用户在小程序里自行记录的食堂菜品估算值，菜品营养为数据库平均值，"
        "份数为用户自选，均非称重或实验室检测结果，不能作为诊断依据。"
        "「粗判备注」只按当前每日目标做粗略比较，仅供医生快速浏览，请结合病史、化验和用药综合判断。"
    ))
    c.font = Font(size=10, color=灰字)
    c.alignment = Alignment(wrap_text=True, vertical="top")

    _设列宽(ws3, [24, 16, 16, 16])

    buf = io.BytesIO()
    wb.save(buf)
    学号 = user.get("username") or str(user_id)
    return buf.getvalue(), f"饮食记录_{学号}_{起}_{止}.xlsx", len(record_rows), len(明细)
