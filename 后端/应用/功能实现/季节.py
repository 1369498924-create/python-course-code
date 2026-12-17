"""季节判断：只按月份做气象季节划分，供天气与季节推荐共用。"""

SEASONS = {
    "spring": {"name": "春天", "emoji": "🌸"},
    "summer": {"name": "夏天", "emoji": "🌿"},
    "autumn": {"name": "秋天", "emoji": "🍂"},
    "winter": {"name": "冬天", "emoji": "❄️"},
}


def 季节键(month: int) -> str:
    """月份转季节键：3~5 春、6~8 夏、9~11 秋、12~2 冬。"""
    if month in (3, 4, 5):
        return "spring"
    if month in (6, 7, 8):
        return "summer"
    if month in (9, 10, 11):
        return "autumn"
    return "winter"


def 季节名称(season: str, month: int) -> str:
    """季节键转中文名，并按月份细分说法（如 12 月叫寒冬、2 月叫早春），首页标题用。"""
    if season == "spring":
        return "早春" if month == 3 else ("暮春" if month in (4, 5) else "春天")
    if season == "summer":
        return "初夏" if month == 6 else ("盛夏" if month in (7, 8) else "夏天")
    if season == "autumn":
        return "初秋" if month == 9 else ("深秋" if month in (10, 11) else "秋天")
    if month == 12:
        return "初冬"
    if month in (1, 2):
        return "深冬"
    return "冬天"


def 季节信息(month: int) -> dict:
    """返回当前季节的完整描述：键、中文名、月份、当季关键词、推荐理由，供季节推荐接口和前端展示。"""
    key = 季节键(month)
    return {
        "season": key,
        "seasonName": 季节名称(key, month),
        "seasonEmoji": SEASONS[key]["emoji"],
    }
