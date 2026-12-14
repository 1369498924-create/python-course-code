"""构建校园食堂智能问答的训练集与评测集。

数据全部来自本地菜品库和固定营养规则，不调用任何云端接口。
产物目录：D:/本地大模型/models/qa
"""
from __future__ import annotations

import json
import random
from pathlib import Path

BACKEND = Path(r"C:\Users\方越\PycharmProjects3\后端")
OUT = Path(r"D:\本地大模型\models\qa")
OUT.mkdir(parents=True, exist_ok=True)
random.seed(20261201)

SYSTEM = """你是「校园食堂营养助手」的营养顾问，面向中国大学生。
回答要求：
1. 只依据下面给你的真实数据说话，数据里没有的数字不要编。
2. 语气像学长，简洁、具体、可执行，控制在 120 字左右。
3. 涉及疾病诊断或用药时提醒去医院，不要给医疗建议。
4. 用中文回答，不用列表符号堆砌，直接说结论和做法。"""


def load_dishes() -> list[dict]:
    import pymysql
    import os
    from dotenv import load_dotenv
    load_dotenv(BACKEND / ".env")
    conn = pymysql.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"), port=int(os.getenv("DB_PORT", "3306")),
        user=os.getenv("DB_USER", "root"), password=os.getenv("DB_PASSWORD", "root"),
        database=os.getenv("DB_NAME", "canteen"), charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
    )
    cur = conn.cursor()
    cur.execute("""SELECT id, name, category, kind, calories, protein, carbs, fat, fiber,
                          sodium, price, canteen FROM `菜品` ORDER BY id""")
    data = cur.fetchall()
    conn.close()
    return data


def base_facts(cal=0, protein=0, carbs=0, fat=0, fiber=0, sodium=0):
    meals = 0 if cal <= 0 else 2
    return f"""今天（2026-12-01）该用户共记录 {meals} 餐
- 热量：摄入 {cal}千卡 / 目标 2096千卡
- 蛋白质：摄入 {protein}g / 目标 131g
- 碳水：摄入 {carbs}g / 目标 262g
- 脂肪：摄入 {fat}g / 目标 58g
- 膳食纤维：摄入 {fiber}g / 目标 25g
- 钙：摄入 0mg / 目标 800mg
- 铁：摄入 0mg / 目标 12mg
- 维生素C：摄入 0mg / 目标 100mg
- 钠：摄入 {sodium}mg / 目标 2000mg
- 剩余热量额度：{max(2096 - cal, 0)} 千卡"""


def messages(question: str, facts: str, answer: str) -> dict:
    return {"messages": [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"【用户数据】\n{facts}\n\n【用户问题】\n{question}"},
        {"role": "assistant", "content": answer},
    ]}


def dish_line(d: dict) -> str:
    return (f"- 菜品「{d['name']}」：{int(d['calories'])}千卡，蛋白 {d['protein']}g，"
            f"脂肪 {d['fat']}g，碳水 {d['carbs']}g，钠 {d['sodium']}mg，价格 {d['price']}元")


def dish_answer(d: dict) -> str:
    return (f"{d['name']}一份约 {int(d['calories'])} 千卡，蛋白质 {float(d['protein']):.1f}g、"
            f"碳水 {float(d['carbs']):.1f}g、脂肪 {float(d['fat']):.1f}g、钠 {int(d['sodium'])}mg。"
            f"想控制热量的话，配一份绿叶菜，主食减半更稳。")


TRAIN, EVAL = [], []


def add(question, facts, answer, category, must=None):
    TRAIN.append(messages(question, facts, answer))


def main():
    dishes = load_dishes()
    print(f"菜品 {len(dishes)} 条")

    # 1. 单菜营养：每道菜 2 个问法，其中 1 个进评测
    for i, d in enumerate(dishes):
        facts = base_facts() + "\n" + dish_line(d)
        qs = [f"{d['name']}热量多少", f"{d['name']}的营养怎么样"]
        add(qs[0], facts, dish_answer(d), "dish", [d["name"], str(int(d["calories"]))])
        add(qs[1], facts, dish_answer(d), "dish", None)
        if i % 20 == 0:
            EVAL.append({"question": qs[0], "facts": facts,
                         "must": [d["name"], str(int(d["calories"]))], "category": "dish"})

    # 2. 推荐搭配
    picks = [d for d in dishes if 100 <= d["calories"] <= 500]
    for _ in range(120):
        a, b, c = random.sample(picks, 3)
        facts = base_facts(cal=random.choice([0, 300, 700, 1100])) + "\n" + \
            f"- 当前推荐：{a['name']}({int(a['calories'])}千卡)、{b['name']}({int(b['calories'])}千卡)、{c['name']}({int(c['calories'])}千卡)"
        ans = (f"今天推荐{a['name']}、{b['name']}和{c['name']}，合计约 "
               f"{int(a['calories'] + b['calories'] + c['calories'])} 千卡。"
               f"一荤一素一主食，蛋白质和纤维都能顾到；别再配含糖饮料。")
        add("晚饭吃什么", facts, ans, "recommend", [a["name"], b["name"]])
        if _ % 12 == 0:
            EVAL.append({"question": "晚饭吃什么", "facts": facts,
                         "must": [a["name"], b["name"]], "category": "recommend"})

    # 3. 今日摄入与超标
    for cal in (0, 350, 900, 1600, 2100, 2600):
        facts = base_facts(cal=cal, protein=round(cal * 0.05), carbs=round(cal * 0.12),
                           fat=round(cal * 0.03), fiber=round(cal * 0.008), sodium=round(cal * 0.8))
        if cal > 2096:
            ans = (f"今天已摄入 {cal} 千卡，超过目标约 {cal - 2096} 千卡。"
                   f"下一餐只打一荤一素，别加油炸和含糖饮料；想抵掉可以看「运动消耗」页。")
        else:
            ans = (f"今天摄入 {cal} 千卡，目标 2096 千卡，还剩 {2096 - cal} 千卡。"
                   f"按一荤一素一主食打，差不多刚好。")
        add("我今天吃了多少", facts, ans, "intake", [str(cal), "2096"])
        if cal == 0:
            EVAL.append({"question": "我今天吃了多少", "facts": facts,
                         "must": ["没有"], "category": "intake"})
        elif cal in (2100, 2600):
            EVAL.append({"question": "我今天吃了多少", "facts": facts,
                         "must": [str(cal)], "category": "intake"})
        add("我是不是吃超了", facts, ans, "over", [str(cal)] if cal > 2096 else ["没有", "没超"])
        if cal in (2100, 2600):
            EVAL.append({"question": "我是不是吃超了", "facts": facts,
                         "must": ["超过"], "category": "over"})

    # 4. 疾病与特殊人群
    condition_cases = [
        ("我有高血压，食堂怎么吃", "高血压重点控钠，少选卤味、咸菜、浓汤和辣酱，每天钠别超过 2000mg。"
         "打菜多选清蒸、白灼、炖菜，主食正常吃，多吃绿叶菜。", ["盐", "2000"]),
        ("我血糖高，主食怎么选", "血糖高优先选杂粮饭、玉米、红薯，少选白粥、甜点和含糖饮料。"
         "吃饭顺序先菜、再肉、最后主食，血糖会稳一些；具体用药听医生的。", ["杂粮", "主食"]),
        ("我血脂高，不能吃什么", "血脂高少选油炸、肥肉、动物内脏和奶油点心，多选鱼、豆腐、鸡胸肉。"
         "炒菜让师傅少放油，主食别过量。", ["油炸", "内脏"]),
        ("我尿酸高，哪些菜要避开", "尿酸高少选内脏、浓肉汤、海鲜和啤酒，食堂里的卤味和火锅汤底也尽量避开。"
         "多喝水，蛋白质优先鸡蛋、牛奶、豆腐。", ["内脏", "海鲜"]),
        ("我在减脂，晚饭怎么搭配", "减脂晚餐选一份瘦肉或鱼、两份蔬菜、半份主食，热量控制在 400 千卡左右。"
         "别用油炸和糖醋做法，七点前吃完更好。", ["400", "蔬菜"]),
        ("我要增肌，蛋白质怎么补", "增肌每餐加一份鸡胸肉、鱼、鸡蛋或豆腐，一天蛋白质按体重每公斤 1.6g 左右。"
         "训练后半小时内补一份蛋白加主食，别只喝蛋白粉。", ["1.6", "蛋白质"]),
    ]
    for q, a, must in condition_cases:
        add(q, base_facts(), a, "health")
        EVAL.append({"question": q, "facts": base_facts(),
                     "must": must, "category": "health"})

    # 5. 预算与食堂场景
    budget_cases = [
        ("我一天饭钱只有 30 块，怎么吃", "30 块优先保蛋白质：早餐鸡蛋加豆浆，午晚餐各一荤一素加米饭，"
         "少选炸鸡和奶茶，食堂窗口的套餐通常比单点划算。"),
        ("食堂哪个窗口性价比高", "优先选称重自选和套餐窗口，同样价格能多拿蔬菜；"
         "炸物和精品菜窗口单价高，偶尔吃就行。"),
        ("晚上十点下课还能吃什么", "太晚别吃油炸和烧烤，选关东煮、鸡蛋、牛奶、玉米或水果，"
         "热量控制在 200 千卡以内，吃完别马上躺。"),
    ]
    for q, a in budget_cases:
        add(q, base_facts(), a, "budget")

    # 6. 运动抵热量
    for surplus in (100, 300, 500):
        facts = base_facts(cal=2096 + surplus)
        ans = (f"今天超过目标 {surplus} 千卡。按 60kg 体重算，慢跑约 {round(surplus / 10)} 分钟、"
               f"快走约 {round(surplus / 5)} 分钟能抵掉；具体换算在「运动消耗」页。")
        add("吃超了要运动多久", facts, ans, "exercise", [str(surplus)])
        if surplus == 300:
            EVAL.append({"question": "吃超了要运动多久", "facts": facts,
                         "must": ["300", "分钟"], "category": "exercise"})

    # 7. App 使用与通用营养
    faq = [
        ("怎么记录一顿饭", "打开「记录」页拍餐盘，识别后确认菜名和份量，点保存就会算进今天的营养。"
         "认错了可以手动改菜名，再保存一次。"),
        ("识别不准怎么办", "先确认光线够、餐盘别叠太满；识别后手动改菜名和份量最准。"
         "菜品库没有的菜，系统会用本地模型估营养，保存前看一眼数字。"),
        ("每天热量目标怎么算", "目标按身高、体重、年龄、性别和活动量算，减脂会在这个基础上留缺口。"
         "在「我的-健康档案」改体重和目标，数字会跟着变。"),
        ("膳食纤维吃什么够", "一天 25g 纤维，食堂里靠绿叶菜、菌菇、豆类和玉米。"
         "每餐至少一份蔬菜，主食换一半杂粮，基本能到。"),
        ("钠吃多了会怎样", "钠长期超标容易血压高、水肿。食堂重点避开卤味、咸菜、辣酱和浓汤，"
         "每天控制在 2000mg 以内，多喝水。"),
    ]
    for q, a in faq:
        add(q, base_facts(), a, "faq")

    # 8. 事实约束：没有数据不要编
    add("我今天蛋白质吃了多少", base_facts(protein=0), "今天还没有记录，蛋白质摄入是 0g，目标是 131g。"
        "先记录一餐，我才能按实际数据帮你算缺口。", "intake")

    # 打乱训练集
    random.shuffle(TRAIN)
    with open(OUT / "qa_train.jsonl", "w", encoding="utf-8") as f:
        for item in TRAIN:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    with open(OUT / "qa_eval.jsonl", "w", encoding="utf-8") as f:
        for item in EVAL:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    print(f"训练 {len(TRAIN)} 条，评测 {len(EVAL)} 条")
    print(f"输出 {OUT}")


if __name__ == "__main__":
    main()
