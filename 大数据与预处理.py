# ========== 导入所有需要的库 ==========
import requests
from bs4 import BeautifulSoup
import smtplib
from email.mime.text import MIMEText
from email.header import Header
import schedule
import time


# ========== 1. 请求网页函数 ==========
def page_request(url, header):
    response = requests.get(url=url, headers=header)
    html = response.content.decode("UTF-8")
    return html


# ========== 2. 解析网页，提取热搜数据 ==========
def page_parse(html):
    soup = BeautifulSoup(html, 'lxml')
    news = []

    # 提取所有热搜标题和链接
    urls_title = soup.select('#pl_top_realtimehot > table > tbody > tr > td.td-02 > a')
    # 提取所有热搜热度
    hotness = soup.select('#pl_top_realtimehot > table > tbody > tr > td.td-02 > span')

    for i in range(len(urls_title)):
        item = {}
        title = urls_title[i].get_text()
        url = urls_title[i].get('href')

        # 处理异常链接
        if url == 'javascript:void(0);':
            url = urls_title[i].get('href_to')

        # 第一条是置顶，没有热度，标记为top
        if i == 0:
            hot = 'top'
        else:
            hot = hotness[i - 1].get_text()

        item['title'] = title
        item['url'] = "https://s.weibo.com" + url
        item['hot'] = hot
        news.append(item)

    # 控制台打印一下，方便看有没有爬取成功
    for element in news:
        print(element['title'] + '\t' + element['hot'] + '\t' + element['url'])

    # 调用发送邮件
    send_mail(news)


# ========== 3. 发送邮件函数 ==========
def send_mail(news):
    # ====================== 这里改成你自己的信息 ======================
    from_addr = '1369498924@qq.com'  # 发件人邮箱
    password = 'dckafzvbjdaaihaa'  # 刚才生成的授权码，不是QQ密码
    to_addr = '1369498924@qq.com'  # 收件人邮箱，可以和发件人一样
    # =================================================================

    mail_host = 'smtp.qq.com'  # QQ邮箱SMTP服务器地址，不用改

    # 拼接邮件正文内容
    get_time = time.strftime('%Y-%m-%d %X', time.localtime(time.time()))
    content = ''
    for i in range(len(news)):
        content += str(i) + '、\t' + news[i]['title'] + '\t' + '热度:' + news[i]['hot'] + '\t' + '链接:' + news[i][
            'url'] + ' \n'
    content += '\n获取时间：' + get_time + '\n'

    # 设置邮件格式
    msg = MIMEText(content, 'plain', 'utf-8')
    msg['From'] = Header(f'{from_addr.split("@")[0]} <{from_addr}>')
    msg['Subject'] = Header('微博热搜定时推送', 'utf-8')

    # 连接SMTP服务器并发送
    try:
        smtp = smtplib.SMTP(mail_host, 587)
        smtp.connect(mail_host, 587)
        smtp.ehlo()
        smtp.starttls()  # 开启TLS加密
        smtp.login(from_addr, password)
        smtp.sendmail(from_addr, to_addr, msg.as_string())
        print("✅ 邮件发送成功")
        smtp.quit()
    except Exception as e:
        print("❌ 邮件发送失败，错误原因：", e)


# ========== 4. 单次任务：爬取+发邮件 ==========
def job():
    print('\n************** 开始爬取微博热搜 **************')

    # ====================== 这里改成你第二步获取的请求头 ======================
    header = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/153.0.0.0 Safari/537.36 Edg/153.0.0.0',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7',
        'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8,en-GB;q=0.7,en-US;q=0.6',
        'Accept-Encoding': 'gzip, deflate, br, zstd',
        'Cookie': '_s_tentry=passport.weibo.com; Apache=1062518609090.3505.1790124492807; SINAGLOBAL=1062518609090.3505.1790124492807; ULV=1790124492809:1:1:1:1062518609090.3505.1790124492807:; SCF=AqvhOLTbIvVAhGAMOti7hOsoCGNAg-5amZqlaVfka4nC1sLDZQYQDhVmsbN8ncTXpViABxkqq73rJoW75XN2FGo.; SUB=_2A25Ht1G3DeThGeBK7FoQ-C3NyjuIHXVkzet_rDV8PUNbmtAbLUj5kW9NR2m4wClnXcO71aovTfjaBfH0fufJhj45; SUBP=0033WrSXqPxfM725Ws9jqgMF55529P9D9W54VX0iDN0wdAJ5n56hsxeJ5JpX5KzhUgL.FoqXS0np1hepeKM2dJLoIEXLxK.L1hML12BLxK-LB.2L1hqLxKqL1-eL1h5LxKqLBoMLBo2LxKqL1heL1h-t; ALF=02_1792716519'
    }

    # ======================================================================

    url = 'https://s.weibo.com/top/summary'
    html = page_request(url=url, header=header)
    page_parse(html)


# ========== 5. 主程序：定时执行 ==========
if __name__ == "__main__":
    # 先执行一次，不用等20秒
    job()

    # 设置每20秒执行一次
    schedule.every(20).seconds.do(job)

    # 循环运行定时任务
    while True:
        schedule.run_pending()
        time.sleep(1)
