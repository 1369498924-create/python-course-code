// 【模块职责】职责：今日营养报告，按营养素给出完成度与建议，并可生成分享海报。
// 上游：首页“营养报告”入口、排行榜页的“看看报告”。
// 下游：日报接口（读每日营养统计与目标）、海报用 canvas 本地绘制。
const api = require('../../接口/接口请求.js');

Page({
  data: {
    period: 'weekly',
    report: null,
    loading: true,
    shareText: ''
  },

  // 进入报告页先按周报加载一次（data.period 初始为 weekly），用户再切日/月。
  onLoad() {
    this.loadReport();
  },

  // 切换日报 / 周报 / 月报：同步周期、清空上一份报告并立刻重新请求，避免切换瞬间还显示上一段时期的数据。
  switchPeriod(e) {
    const period = e.currentTarget.dataset.period;
    if (period === this.data.period) return;
    this.setData({ period, report: null, loading: true });
    this.loadReport();
  },

  // 按当前周期调对应接口取报告，把每天的柱状图高度换算成占目标热量的百分比（夹在 6~100 之间，太矮看不见、太高溢出），再取一句可分享文案；任何一步失败都只收起加载态，不影响页面。
  loadReport() {
    const apiCall = this.data.period === 'monthly' ? api.getMonthlyReport
      : (this.data.period === 'daily' ? api.getDailyReport : api.getWeeklyReport);
    apiCall().then(res => {
      const report = (res && res.data) || {};
      const daily = (report.daily || []).map(d => ({
        ...d,
        barHeight: Math.max(6, Math.min(100, Math.round((Number(d.calories) || 0) / Math.max(Number(report.targets && report.targets.calories) || 1, 1) * 100)))
      }));
      this.setData({ report: { ...report, daily }, loading: false });
      return api.getReportShareText(this.data.period);
    }).then(res => {
      this.setData({ shareText: (res && (res.data || res).text) || '' });
    }).catch(() => this.setData({ loading: false }));
  },

  // 转发时优先用后端生成的话术，取不到就按周期和健康分拼一句，分享路径回到报告页。
  onShareAppMessage() {
    const report = this.data.report || {};
    return {
      title: this.data.shareText || ('我的营养' + (this.data.period === 'monthly' ? '月' : (this.data.period === 'daily' ? '日' : '周')) + '报：健康分 ' + (report.score || '—')),
      path: '/页面/营养报告/营养报告'
    };
  }
});
