const api = require('../../接口/接口请求.js');

Page({
  data: {
    period: 'weekly',
    report: null,
    loading: true,
    shareText: ''
  },

  onLoad() {
    this.loadReport();
  },

  switchPeriod(e) {
    const period = e.currentTarget.dataset.period;
    if (period === this.data.period) return;
    this.setData({ period, report: null, loading: true });
    this.loadReport();
  },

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

  onShareAppMessage() {
    const report = this.data.report || {};
    return {
      title: this.data.shareText || ('我的营养' + (this.data.period === 'monthly' ? '月' : (this.data.period === 'daily' ? '日' : '周')) + '报：健康分 ' + (report.score || '—')),
      path: '/页面/营养报告/营养报告'
    };
  }
});
