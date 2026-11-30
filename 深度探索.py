import logging
import re
from typing import List, Tuple
from bs4 import BeautifulSoup

# ====================== 【配置区域，统一管理参数】 ======================
LOCAL_HTML_PATH = "cs.html"
TITLE_OUTPUT = "news_title.txt"
FULL_OUTPUT = "news_title_content.txt"

# ====================== 【日志模块初始化】 ======================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
logger = logging.getLogger(__name__)

# ====================== 【工具函数：文本清洗】 ======================
def clean_text(raw: str) -> str:
    """去除多余空白符、换行，规范化文本"""
    text = re.sub(r"\s+", "\n", raw.strip())
    return text

# ====================== 【业务层：读取本地HTML，解析新闻】 ======================
def parse_local_news() -> List[Tuple[str, str]]:
    """读取本地快照文件，解析页面a标签，筛选新闻条目，集合去重"""
    try:
        with open(LOCAL_HTML_PATH, "r", encoding="utf-8") as f:
            html_content = f.read()
    except FileNotFoundError:
        logger.error(f"错误：找不到文件 {LOCAL_HTML_PATH}，请确认文件放在项目根目录！")
        raise SystemExit(1)

    soup = BeautifulSoup(html_content, "html.parser")
    all_a_tags = soup.find_all("a")
    news_list: List[Tuple[str, str]] = []
    exist_href = set()

    for tag in all_a_tags:
        title = tag.get_text(strip=True)
        href = tag.get("href", "")
        # ✅ 修改：匹配中文【】方括号，就是你截图页面上新闻的格式【06.16】
        if title.startswith("【") and "】" in title and len(href) > 0:
            if href not in exist_href:
                exist_href.add(href)
                news_list.append((title, href))
    logger.info(f"本地HTML解析完成，共提取 {len(news_list)} 条新闻")
    return news_list

# ====================== 【持久化函数：写入文件】 ======================
def save_only_title(news_data: List[Tuple[str, str]]):
    """任务1：仅把新闻标题写入txt文件"""
    with open(TITLE_OUTPUT, "w", encoding="utf-8") as file:
        for title, _ in news_data:
            file.write(title + "\n")
    logger.info(f"任务1完成，新闻标题已保存至 {TITLE_OUTPUT}")

def save_title_and_info(news_data: List[Tuple[str, str]]):
    """任务2：保存序号、标题、原始链接，附加实验说明文本"""
    with open(FULL_OUTPUT, "w", encoding="utf-8") as file:
        for index, (title, href) in enumerate(news_data, start=1):
            file.write("=" * 60 + "\n")
            file.write(f"序号：{index}\n")
            file.write(f"新闻标题：{title}\n")
            file.write(f"原始超链接：{href}\n")
            file.write("新闻正文：\n")
            file.write("【本地网页快照解析模式】\n")
            file.write("目标网站页面采用JS动态渲染技术，requests库无法直接获取动态加载内容。\n")
            file.write("本实验采用浏览器预渲染页面并保存快照方案，不发起外网HTTP请求，避免链接失效、网络超时等问题。\n")
            file.write("\n")
    logger.info(f"任务2完成，新闻信息已保存至 {FULL_OUTPUT}")

# ====================== 程序入口 ======================
def main():
    logger.info("===== 本地网页快照解析程序启动 =====")
    news_result = parse_local_news()
    save_only_title(news_result)
    save_title_and_info(news_result)
    logger.info("===== 所有任务执行完毕 =====")

if __name__ == "__main__":
    main()
